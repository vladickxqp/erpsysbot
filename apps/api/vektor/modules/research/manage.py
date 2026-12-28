"""Automatic strategy management: applies the selector's rules and tells the bots which combinations may trade.

Runs hourly and after every research run. Only combinations change hands; risk, mode, limits and leverage are
never touched, and live trading cannot be reached from here. Every change is stored with its reasons and sent to
the admin's Telegram.

While a research run is under way the evaluations are half old and half new (or a new coin is only partly
measured), so the pooled family numbers move with every finished combination. Until the run is through only
pauses are applied; admissions and moves between Paper and Demo wait for the complete picture.
"""

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.admin.service import admin_id
from vektor.modules.bot.models import Bot, Position
from vektor.modules.research import selector
from vektor.modules.research.models import StrategyDecision, StrategyEvaluation, StrategyStage
from vektor.modules.signals.models import TradingSignal
from vektor.modules.strategy import registry

log = logging.getLogger("vektor.research")
KIND = "research.manage"


def combo(strategy_id: str, symbol: str) -> str:
    return f"{strategy_id}|{symbol}"


def _newest(db: Session, strategy_id: str, symbol: str) -> StrategyEvaluation | None:
    return db.scalar(
        select(StrategyEvaluation)
        .where(StrategyEvaluation.strategy_id == strategy_id, StrategyEvaluation.symbol == symbol)
        .order_by(StrategyEvaluation.created_at.desc())
        .limit(1)
    )


def forward_r(db: Session, strategy_id: str, symbol: str, since: datetime) -> list[float]:
    """Resolved scanner signals since `since`, as R before costs: target = its R, stop = -1, expired = 0."""
    rows = db.scalars(
        select(TradingSignal)
        .where(
            TradingSignal.strategy_id == strategy_id,
            TradingSignal.symbol == symbol,
            TradingSignal.candle_time >= since,
            TradingSignal.status.in_(("hit_take", "hit_stop", "expired")),
        )
        .order_by(TradingSignal.candle_time)
    )
    return [float(r.result_r) if r.result_r is not None else 0.0 for r in rows]


def forward_days(db: Session, strategy_id: str, symbol: str, since: datetime) -> float:
    """Days between the first and the last resolved forward signal since `since`."""
    from sqlalchemy import func

    first, last = db.execute(
        select(func.min(TradingSignal.candle_time), func.max(TradingSignal.candle_time)).where(
            TradingSignal.strategy_id == strategy_id,
            TradingSignal.symbol == symbol,
            TradingSignal.candle_time >= since,
            TradingSignal.status.in_(("hit_take", "hit_stop", "expired")),
        )
    ).one()
    return (last - first).total_seconds() / 86400 if first and last else 0.0


def demo_r(db: Session, strategy_id: str, symbol: str, since: datetime) -> list[float]:
    """Closed demo trades of this combination since `since`, as result / planned risk (after costs)."""
    rows = db.scalars(
        select(Position)
        .where(
            Position.strategy_id == strategy_id,
            Position.symbol == symbol,
            Position.mode == "demo",
            Position.status == "closed",
            Position.opened_at >= since,
        )
        .order_by(Position.closed_at)
    )
    return [float(p.pnl / p.initial_risk) for p in rows if p.pnl is not None and p.initial_risk]


def fragile(ev: StrategyEvaluation | None) -> bool:
    """The unseen trades no longer earn once slippage is doubled: too thin an edge to rely on in real fills."""
    stress = ((ev.detail or {}).get("stress") or {}).get("slippage_x2") if ev else None
    return bool(stress) and stress.get("survives") is False


def _entered_by(db: Session, strategy_id: str, symbol: str) -> str | None:
    """First reason of the newest decision that moved this combination into Demo."""
    d = db.scalar(
        select(StrategyDecision)
        .where(
            StrategyDecision.strategy_id == strategy_id,
            StrategyDecision.symbol == symbol,
            StrategyDecision.stage_to == "demo",
        )
        .order_by(StrategyDecision.created_at.desc())
        .limit(1)
    )
    return d.reasons[0] if d and d.reasons else None


def expected_r(db: Session, strategy_id: str, symbol: str) -> float:
    """Tested result per trade in R (unseen data) of the newest evaluation; 0 when unknown."""
    from vektor.modules.research import family, scoring

    ev = _newest(db, strategy_id, symbol)
    oos = (ev.detail or {}).get("out_of_sample") or {} if ev else {}
    if (oos.get("trades") or 0) < scoring.MIN_OOS_TRADES:
        # too few trades on this coin to mean anything: the family's pooled figure stands in
        return family.families(db).get(strategy_id, {}).get("expected_r") or 0.0
    win_rate, avg_win, avg_loss = oos.get("win_rate"), oos.get("avg_win"), oos.get("avg_loss")
    if win_rate is None or not avg_win or not avg_loss:
        return 0.0
    p = win_rate / 100
    return p * avg_win / abs(avg_loss) - (1 - p)


def seed(db: Session, now: datetime) -> None:
    """First run: what the owner already trades in demo stays in demo (and the bot keeps trading exactly that)."""
    if db.scalar(select(StrategyStage.strategy_id).limit(1)) is not None:
        return
    owner = admin_id(db)
    bot = db.scalar(select(Bot).where(Bot.owner_id == owner)) if owner else None
    if bot is None or bot.mode != "demo":
        return
    # the owner agreed to automatic demo management (2026-12-01); the bot keeps exactly its current combinations
    bot.auto_manage = True
    bot.combos = sorted(combo(sid, symbol) for sid in bot.strategies for symbol in bot.symbols)
    for sid in bot.strategies:
        for symbol in bot.symbols:
            db.add(StrategyStage(strategy_id=sid, symbol=symbol, stage="demo", since=now, evidence={}))
            db.add(
                StrategyDecision(
                    strategy_id=sid,
                    symbol=symbol,
                    stage_from="none",
                    stage_to="demo",
                    reasons=["configured_by_user"],
                    evidence={},
                )
            )
    db.flush()


def owner_families() -> frozenset[str]:
    """Strategy sides the owner trades in Demo as a forward test (setting DEMO_FORWARD_FAMILIES)."""
    return get_settings().forward_families


def apply_rules(db: Session, now: datetime, frozen: bool = False) -> list[StrategyDecision]:
    from vektor.modules.research import family

    families = family.families(db)
    owner_tests = owner_families()
    decisions = []
    for sid in registry.research_ids():
        for symbol in get_settings().symbols:
            row = db.get(StrategyStage, (sid, symbol))
            if row is None:
                row = StrategyStage(strategy_id=sid, symbol=symbol, stage="none", since=now, evidence={})
                db.add(row)
            ev = _newest(db, sid, symbol)
            entered = _entered_by(db, sid, symbol) if row.stage == "demo" else None
            facts = selector.Facts(
                stage=row.stage,
                since=row.since,
                evaluation=ev.status if ev else None,
                evaluated_at=ev.created_at if ev else None,
                forward_r=forward_r(db, sid, symbol, row.since) if row.stage in ("paper", "demo") else [],
                demo_r=demo_r(db, sid, symbol, row.since) if row.stage == "demo" else [],
                forward_days=forward_days(db, sid, symbol, row.since) if row.stage == "paper" else 0.0,
                score=ev.score if ev else None,
                fragile=fragile(ev),
                family_ok=families.get(sid, {}).get("robust", True),
                family_proven=families.get(sid, {}).get("proven", False),
                family_entry=families.get(sid, {}).get("entry_ok", True),
                confirmed=entered == "forward_confirmed",
                owner_test=sid in owner_tests,
                owner_entry=entered == "owner_forward_test",
            )
            new, reasons = selector.decide(facts)
            evidence = selector.summary(facts)
            if ev is not None:
                evidence["score"] = ev.score
            if sid in families:
                evidence["family"] = {
                    k: families[sid][k]
                    for k in (
                        "coins",
                        "in_sample_net",
                        "oos_net",
                        "oos_net_slippage_x2",
                        "robust",
                        "entry_ok",
                        "proven",
                    )
                    if k in families[sid]
                }
            row.evidence = evidence
            if new == row.stage or (frozen and new != "paused"):
                continue
            if new in ("paper", "demo") and ev is not None:
                f = (ev.detail or {}).get("regime_filter") or {}
                row.allowed_states = f.get("allowed") if f.get("helps") else None
            d = StrategyDecision(
                strategy_id=sid, symbol=symbol, stage_from=row.stage, stage_to=new, reasons=reasons, evidence=evidence
            )
            row.stage, row.since = new, now
            db.add(d)
            decisions.append(d)
    db.flush()
    return decisions


def sync_bots(db: Session, only: Bot | None = None) -> None:
    """Bots with automatic management trade only the combinations the pipeline allows for their mode."""
    stages = list(db.scalars(select(StrategyStage).where(StrategyStage.stage.in_(("paper", "demo")))))
    for bot in [only] if only is not None else db.scalars(select(Bot).where(Bot.auto_manage.is_(True))):
        allowed = {"demo": ("demo",), "paper": ("paper", "demo")}.get(bot.mode, ())
        chosen = sorted(combo(s.strategy_id, s.symbol) for s in stages if s.stage in allowed)
        if bot.combos == chosen:
            continue
        bot.combos = chosen
        if chosen:  # keep the lists the interface shows in line; an empty choice keeps them and trades nothing
            bot.strategies = sorted({c.split("|")[0] for c in chosen})
            bot.symbols = sorted({c.split("|")[1] for c in chosen})


def manage(db: Session, now: datetime | None = None, frozen: bool = False) -> list[StrategyDecision]:
    """frozen: a research run is rewriting the evaluations, so only pauses are applied."""
    now = now or datetime.now(UTC)
    seed(db, now)
    decisions = apply_rules(db, now, frozen)
    sync_bots(db)
    owner = admin_id(db)
    if decisions and owner is not None:
        from vektor.modules.notify import texts
        from vektor.modules.notify.service import notify

        loc = texts.locale(db, owner)
        for d in decisions:
            notify(db, owner, "research", texts.decision_msg(loc, d))
    return decisions


@queue.handler(KIND)
def manage_job(db: Session, job: Job) -> None:
    from vektor.modules.research import service

    decisions = manage(db, frozen=service.running(db))
    if decisions:
        log.info("strategy management: %s", ", ".join(f"{d.strategy_id}/{d.symbol} -> {d.stage_to}" for d in decisions))
