"""Research runs: every strategy on every pair, measured the same way and stored with a score and a verdict.

One job evaluates one (pair, strategy) and queues the next, so the bot's own jobs run in between. A run starts
by itself once a week and can be started by the admin. Nothing here changes what the bot trades.
"""

import logging
import uuid
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

import pandas as pd
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.admin.service import admin_id, require_admin
from vektor.modules.analysis.regime import classify
from vektor.modules.backtest import engine
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated, audit
from vektor.modules.marketdata import service as market
from vektor.modules.marketdata.models import Instrument as InstrumentRow
from vektor.modules.research import scoring
from vektor.modules.research.models import StrategyEvaluation
from vektor.modules.risk.manager import Instrument
from vektor.modules.strategy import registry

log = logging.getLogger("vektor.research")
router = APIRouter()
TRAIN_SHARE = 0.6
INITIAL = 100.0
RUN_EVERY = timedelta(days=7)
KIND = "research.evaluate"


def data_quality(df: pd.DataFrame) -> dict:
    """What the candles look like before anything is concluded from them."""
    gaps = df.index.to_series().diff().dropna()
    holes = gaps[gaps > engine.M15]
    return {
        "candles": int(len(df)),
        "from": str(df.index[0]),
        "to": str(df.index[-1]),
        "gaps": int(len(holes)),
        "missing_candles": int(sum(g / engine.M15 - 1 for g in holes)),
        "longest_gap_hours": float(holes.max() / pd.Timedelta(hours=1)) if len(holes) else 0.0,
        "zero_volume": int((df["volume"] == 0).sum()),
        "problems": engine.validate(df),
    }


def _states(trades: list, h4: pd.DataFrame) -> list:
    """The 4h market regime at each trade's entry, from candles closed by then."""
    out = []
    for t in trades:
        closed = h4.iloc[: h4.index.searchsorted(pd.Timestamp(t.entry_time) - engine.H4, side="right")]
        out.append(classify(closed.iloc[-260:]))
    return out


def _by_regime(trades: list, states: list[str]) -> dict:
    """Trade results grouped by a market state at the moment of entry."""
    groups: dict[str, list[float]] = {}
    for t, state in zip(trades, states, strict=True):
        groups.setdefault(state, []).append(t.pnl)
    out = {}
    for label, pnls in groups.items():
        pf = scoring.profit_factor(pnls)
        out[label] = {
            "trades": len(pnls),
            "net_profit": sum(pnls),
            "profit_factor": None if pf is None or pf == float("inf") else pf,
            "win_rate": sum(1 for x in pnls if x > 0) / len(pnls) * 100,
        }
    return out


RESEARCH_LEVERAGE = 10  # ceiling used when measuring futures; the risk per trade does not depend on it


def long_market(db: Session) -> str:
    """Where the owner's bot trades long signals; research measures the long side there."""
    from vektor.modules.bot.models import Bot

    owner = admin_id(db)
    bot = db.scalar(select(Bot).where(Bot.owner_id == owner)) if owner else None
    return bot.market if bot is not None else "spot"


# how futures orders are filled in the evaluation; a research script may switch it to compare
EXECUTION: dict[str, bool] = {"maker_entry": False, "maker_take": False}


def evaluate(
    df: pd.DataFrame,
    instrument: Instrument,
    strategy_id: str,
    params=None,
    funding: pd.Series | None = None,
    market_kind: str = "spot",
) -> dict:
    """Measure one strategy on one pair's 15m candles. Pure: no database.

    A ".short" id runs the strategy's short side (futures, leverage 1) with the funding rates given.
    """
    module = registry.get(strategy_id)
    base, side = registry.split(strategy_id)
    params = params if params is not None else module.Params()
    prep = engine.prepare(df)
    start, end = df.index[0], df.index[-1]
    split = start + (end - start) * TRAIN_SHARE
    kw = {"instrument": instrument, "initial": INITIAL, "strategy": base, "side": side}
    if side == "short" or market_kind == "perp":
        kw |= {"market": "perp", "max_leverage": RESEARCH_LEVERAGE, "funding": funding} | EXECUTION
    if side == "short":
        kw |= {"signal_prep": engine.prepare(engine.mirror(df)), "mirror_scale": engine.mirror_k(df)}
    runs = {
        "in_sample": engine.run(prep, params, end=split, **kw),
        "out_of_sample": engine.run(prep, params, start=split, **kw),
    }
    year = pd.Timedelta(days=365)
    spans = {"in_sample": (split - start) / year, "out_of_sample": (end - split) / year}
    pnls = {k: [t.pnl for t in r.trades] for k, r in runs.items()}
    detail = {k: scoring.trade_metrics(pnls[k], INITIAL, spans[k]) for k in runs}
    everything = runs["in_sample"].trades + runs["out_of_sample"].trades
    detail["all"] = scoring.trade_metrics([t.pnl for t in everything], INITIAL, (end - start) / year)
    states = _states(everything, prep.h4)
    detail["by_regime"] = _by_regime(everything, [s.label for s in states])
    detail["by_trend"] = _by_regime(everything, [s.trend for s in states])
    detail["by_volatility"] = _by_regime(everything, [s.volatility for s in states])
    n_is = len(runs["in_sample"].trades)
    pairs = [(f"{s.trend}/{s.volatility}", t.pnl) for s, t in zip(states, everything, strict=True)]
    detail["regime_filter"] = scoring.regime_filter(pairs[:n_is], pairs[n_is:])
    exits: dict[str, int] = {}
    for t in everything:
        exits[t.exit_reason] = exits.get(t.exit_reason, 0) + 1
    detail["exits"] = exits
    detail["refused"] = {k: r.refused for k, r in runs.items()}
    oos = [(t.qty * (t.entry + t.exit), t.pnl) for t in runs["out_of_sample"].trades]
    # unseen trades again with slippage doubled, and with fee and slippage doubled
    detail["stress"] = {
        "slippage_x2": scoring.cost_stress(oos, params.slippage_rate),
        "costs_x2": scoring.cost_stress(oos, params.fee_rate + params.slippage_rate),
    }
    span = (end - start).total_seconds()
    placed = [((pd.Timestamp(t.exit_time) - start).total_seconds() / span, t.pnl) for t in everything]
    detail["walk_forward"] = scoring.walk_forward(placed)
    detail["quality"] = scoring.quality(pnls["in_sample"], pnls["out_of_sample"], INITIAL)
    # every trade with its exit time: the family test pools them over all coins, week by week (research.family)
    detail["trades"] = {
        k: [[int(pd.Timestamp(t.exit_time).timestamp()), round(t.pnl, 4)] for t in r.trades] for k, r in runs.items()
    }
    detail["data"] = data_quality(df)
    return {
        "params": {k: v for k, v in asdict(params).items()},
        "period_start": start.to_pydatetime(),
        "split_at": split.to_pydatetime(),
        "period_end": end.to_pydatetime(),
        "score": detail["quality"]["score"],
        "status": detail["quality"]["status"],
        "oos_trades": len(pnls["out_of_sample"]),
        "detail": detail,
    }


def evaluate_and_store(db: Session, run_id: uuid.UUID, symbol: str, strategy_id: str) -> StrategyEvaluation:
    exchange = get_settings().exchange
    module = registry.get(strategy_id)
    now = datetime.now(UTC)
    try:
        df = market.candles_frame(db, exchange, symbol, "15m")
        row = db.get(InstrumentRow, (exchange, symbol))
        if df.empty or row is None:
            raise ValueError("no market data")
        inst = Instrument(symbol, row.qty_step, row.min_qty, row.min_notional, row.price_tick)
        market_kind = "perp" if registry.split(strategy_id)[1] == "short" else long_market(db)
        funding = None
        if market_kind == "perp":
            from vektor.modules.marketdata import derivatives

            funding = derivatives.frame(db, exchange, symbol, "funding")
        result = evaluate(df, inst, strategy_id, funding=funding, market_kind=market_kind)
        result["detail"]["market"] = market_kind
    except Exception as exc:  # noqa: BLE001 - stored as a failed evaluation; the run goes on
        log.exception("evaluation of %s on %s failed", strategy_id, symbol)
        result = {
            "params": {},
            "period_start": now,
            "split_at": now,
            "period_end": now,
            "score": 0.0,
            "status": "ERROR",
            "oos_trades": 0,
            "detail": {"error": f"{type(exc).__name__}: {exc}"[:300]},
        }
    ev = StrategyEvaluation(
        run_id=run_id, strategy_id=strategy_id, strategy_version=module.SPEC.version, symbol=symbol, **result
    )
    db.add(ev)
    db.flush()
    return ev


def start_run(db: Session, symbols: list[str] | None = None, strategies: list[str] | None = None) -> uuid.UUID:
    run_id = uuid.uuid4()
    todo = [[s, sid] for s in (symbols or get_settings().symbols) for sid in (strategies or registry.research_ids())]
    queue.enqueue(db, KIND, {"run": str(run_id), "todo": todo}, max_attempts=1)
    return run_id


def running(db: Session) -> bool:
    return db.scalar(select(Job.id).where(Job.kind == KIND, Job.status.in_(("queued", "running"))).limit(1)) is not None


def schedule_if_due(db: Session) -> bool:
    """Called by the worker: a full run when the newest evaluation is older than a week (or there is none)."""
    newest = db.scalar(select(func.max(StrategyEvaluation.created_at)))
    if running(db) or (newest is not None and datetime.now(UTC) - newest < RUN_EVERY):
        return False
    start_run(db)
    return True


@queue.handler(KIND)
def evaluate_job(db: Session, job: Job) -> None:
    run_id, todo = uuid.UUID(job.payload["run"]), list(job.payload["todo"])
    if not todo:
        return
    symbol, strategy_id = todo[0]
    evaluate_and_store(db, run_id, symbol, strategy_id)
    db.commit()
    if todo[1:]:
        queue.enqueue(db, KIND, {"run": str(run_id), "todo": todo[1:]}, max_attempts=1)
    else:
        finish_run(db, run_id)
    db.commit()


def previous(db: Session, ev: StrategyEvaluation) -> StrategyEvaluation | None:
    return db.scalar(
        select(StrategyEvaluation)
        .where(
            StrategyEvaluation.strategy_id == ev.strategy_id,
            StrategyEvaluation.symbol == ev.symbol,
            StrategyEvaluation.created_at < ev.created_at,
            StrategyEvaluation.run_id != ev.run_id,
        )
        .order_by(StrategyEvaluation.created_at.desc())
        .limit(1)
    )


def finish_run(db: Session, run_id: uuid.UUID) -> None:
    """Tell the admin what the run found: the best combinations and every verdict that changed."""
    from vektor.modules.notify import texts
    from vektor.modules.notify.service import notify

    owner = admin_id(db)
    if owner is None:
        return
    rows = list(db.scalars(select(StrategyEvaluation).where(StrategyEvaluation.run_id == run_id)))
    changes = []
    for ev in rows:
        old = previous(db, ev)
        if old is not None and old.status != ev.status:
            changes.append((ev, old.status))
    notify(db, owner, "research", texts.research_done(texts.locale(db, owner), rows, changes))
    from vektor.modules.research.manage import KIND as MANAGE

    queue.enqueue(db, MANAGE, {}, max_attempts=1)  # verdicts changed: let the selector act on them
    from vektor.modules.research import discovery

    discovery.start(db, run_id)  # a small search around the combinations that came close


def latest(db: Session) -> list[StrategyEvaluation]:
    """The newest evaluation of every (strategy, pair)."""
    newest = (
        select(
            StrategyEvaluation.strategy_id,
            StrategyEvaluation.symbol,
            func.max(StrategyEvaluation.created_at).label("at"),
        )
        .group_by(StrategyEvaluation.strategy_id, StrategyEvaluation.symbol)
        .subquery()
    )
    return list(
        db.scalars(
            select(StrategyEvaluation)
            .join(
                newest,
                (StrategyEvaluation.strategy_id == newest.c.strategy_id)
                & (StrategyEvaluation.symbol == newest.c.symbol)
                & (StrategyEvaluation.created_at == newest.c.at),
            )
            .order_by(StrategyEvaluation.score.desc())
        )
    )


def _row(ev: StrategyEvaluation, deployed: str | None) -> dict:
    d = ev.detail
    return {
        "strategy": ev.strategy_id,
        "version": ev.strategy_version,
        "symbol": ev.symbol,
        "score": ev.score,
        "status": ev.status,
        "deployed": deployed,  # paper | demo when the user's bot trades this combination
        "evaluated_at": ev.created_at.isoformat(),
        "period": [ev.period_start.isoformat(), ev.split_at.isoformat(), ev.period_end.isoformat()],
        "in_sample": d.get("in_sample"),
        "out_of_sample": d.get("out_of_sample"),
        "by_regime": d.get("by_regime", {}),
        "by_trend": d.get("by_trend", {}),
        "by_volatility": d.get("by_volatility", {}),
        "regime_filter": d.get("regime_filter"),
        "exits": d.get("exits", {}),
        "stress": d.get("stress"),
        "walk_forward": d.get("walk_forward"),
        "quality": d.get("quality"),
        "data": d.get("data"),
        "error": d.get("error"),
    }


@router.get("/research/ranking")
def ranking(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    from vektor.modules.bot import service as bot_service

    bot, _ = bot_service.get_or_create(db, auth.user.id)
    rows = latest(db)

    def deployed(ev):
        return bot.mode if ev.strategy_id in bot.strategies and ev.symbol in bot.symbols else None

    from vektor.modules.research.models import StrategyStage

    stages = {(s.strategy_id, s.symbol): s for s in db.scalars(select(StrategyStage))}
    out_rows = []
    for ev in rows:
        r = _row(ev, deployed(ev))
        st = stages.get((ev.strategy_id, ev.symbol))
        r["stage"] = st.stage if st else "none"
        r["stage_since"] = st.since.isoformat() if st else None
        r["stage_evidence"] = st.evidence if st else {}
        r["allowed_states"] = st.allowed_states if st else None
        out_rows.append(r)
    return {
        "running": running(db),
        "evaluated_at": max((ev.created_at for ev in rows), default=None),
        "weights": scoring.WEIGHTS,
        "bar": {
            "min_oos_trades": scoring.MIN_OOS_TRADES,
            "min_significance": scoring.MIN_SIGNIFICANCE,
            "pass_score": scoring.PASS_SCORE,
        },
        "rows": out_rows,
    }


@router.get("/research/families")
def families_view(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """Every strategy side judged on all coins together: the guard against lucky single combinations."""
    from vektor.modules.research import family

    rows = family.families(db)
    return [{"strategy": sid, **rows[sid]} for sid in sorted(rows, key=lambda s: -rows[s]["oos_net"])]


@router.get("/research/decisions")
def decisions(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """The journal of the automatic management: what changed, when and why."""
    from vektor.modules.research.models import StrategyDecision

    rows = db.scalars(select(StrategyDecision).order_by(StrategyDecision.created_at.desc()).limit(50))
    return [
        {
            "time": d.created_at.isoformat(),
            "strategy": d.strategy_id,
            "symbol": d.symbol,
            "from": d.stage_from,
            "to": d.stage_to,
            "reasons": d.reasons,
            "evidence": d.evidence,
        }
        for d in rows
    ]


@router.post("/research/run", status_code=202)
def run_now(auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    if running(db):
        return {"started": False}
    run_id = start_run(db)
    audit(db, auth.user.id, "research_run", None)
    return {"started": True, "run": str(run_id)}


@router.get("/market/phases")
def phases(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """Per pair: the market phase now, since when, and how each strategy did in this kind of trend (4 years)."""
    from vektor.modules.signals.models import MarketState

    settings = get_settings()
    newest: dict[tuple[str, str], StrategyEvaluation] = {(e.strategy_id, e.symbol): e for e in latest(db)}
    out = []
    for symbol in settings.symbols:
        row = db.get(MarketState, (settings.exchange, symbol))
        state = row.state if row else None
        trend = state.split("/")[0] if state else None
        history = []
        for (sid, sym), ev in newest.items():
            if sym != symbol or ev.status == "ERROR":
                continue
            r = (ev.detail.get("by_trend") or {}).get(trend) if trend else None
            if not r or r["trades"] < 5:
                continue
            history.append(
                {
                    "strategy": sid,
                    "status": ev.status,
                    "trades": r["trades"],
                    "net_profit": r["net_profit"],
                    "profit_factor": r["profit_factor"],
                }
            )
        history.sort(key=lambda h: -h["net_profit"])
        out.append(
            {
                "symbol": symbol,
                "state": state,
                "since": row.since.isoformat() if row else None,
                "history": history[:4],
            }
        )
    return out
