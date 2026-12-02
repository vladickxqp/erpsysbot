"""Discovery: a small, limited search for better settings of the strategies that came close.

Protection against fitting the past:
- settings are compared on the in-sample period only; the unseen period is opened once, for the single winner;
- every unseen test of a (strategy, pair) raises the bar for the next one (Bonferroni on the significance);
- every experiment is stored, also the rejected ones, and no setting is ever tested twice;
- a candidate is a proposal: nothing here changes what the bot trades.
"""

import json
import logging
import random
import uuid
from dataclasses import asdict, replace

import pandas as pd
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.admin.service import admin_id
from vektor.modules.backtest import engine
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated
from vektor.modules.marketdata import service as market
from vektor.modules.marketdata.models import Instrument as InstrumentRow
from vektor.modules.research import scoring
from vektor.modules.research.models import DiscoveryExperiment, StrategyEvaluation
from vektor.modules.research.service import INITIAL, RESEARCH_LEVERAGE, TRAIN_SHARE, evaluate, long_market
from vektor.modules.risk.manager import Instrument
from vektor.modules.strategy import registry

log = logging.getLogger("vektor.discovery")
router = APIRouter()
KIND = "research.discover"
MAX_TARGETS = 3  # combinations explored per run
VARIANTS = 6  # settings tried per combination and run
NEAR_SCORE = 45.0  # only combinations that already came close are worth a search
MIN_IS_TRADES = 30
# Neighbouring values around the documented defaults; nothing exotic, so a winner stays explainable.
SPACE: dict[str, dict[str, list]] = {
    "trend_pullback": {"adx_min": [15.0, 18.0, 22.0], "pullback_bars": [4, 6, 8], "reward_risk": [1.5, 2.0, 2.5]},
    "breakout": {
        "volume_min_ratio": [1.2, 1.5, 2.0],
        "max_extension_atr": [0.75, 1.0, 1.5],
        "reward_risk": [1.5, 2.0, 3.0],
    },
    "mean_reversion": {"adx_max": [18.0, 20.0, 25.0], "rsi_max": [25.0, 30.0, 35.0], "stop_atr": [1.0, 1.5]},
    "trend_momentum": {
        "rsi_min": [45.0, 50.0, 55.0],
        "volume_min_ratio": [1.0, 1.2, 1.5],
        "atr_stop_mult": [1.5, 2.0, 3.0],
        "reward_risk": [1.5, 2.0, 3.0],
    },
    "volatility_breakout": {
        "squeeze_rank_max": [0.15, 0.2, 0.3],
        "volume_min_ratio": [1.1, 1.3, 1.6],
        "reward_risk": [1.5, 2.0, 3.0],
        "max_hold_hours": [24, 48, 96],
    },
    "donchian_trend": {"entry_bars": [15, 20, 30, 40], "exit_bars": [5, 10, 15], "stop_atr": [2.0, 2.5, 3.0]},
}


def key(changes: dict) -> str:
    return json.dumps(changes, sort_keys=True, separators=(",", ":"))


def variants(strategy_id: str, tried: set[str], n: int, rng: random.Random) -> list[dict]:
    """Up to n settings that differ from the defaults and were never tried before."""
    space = SPACE.get(strategy_id)
    if not space:
        return []
    base = asdict(registry.get(strategy_id).Params())
    grid = [{}]
    for name, values in space.items():
        grid = [{**g, name: v} for g in grid for v in values]
    fresh = [g for g in grid if any(base[k] != v for k, v in g.items()) and key(g) not in tried]
    rng.shuffle(fresh)
    return fresh[:n]


def neighbours(strategy_id: str, changes: dict) -> list[dict]:
    """Settings one step away from `changes` in a single parameter (from the strategy's search space)."""
    space = SPACE.get(strategy_id) or {}
    base = asdict(registry.get(strategy_id).Params())
    full = {k: changes.get(k, base[k]) for k in space}
    out = []
    for name, values in space.items():
        if full[name] not in values:
            continue
        i = values.index(full[name])
        for j in (i - 1, i + 1):
            if 0 <= j < len(values):
                n = {**full, name: values[j]}
                out.append({k: v for k, v in n.items() if v != base[k]})
    return out


PLATEAU_SHARE = 2 / 3  # of the neighbouring settings must also be profitable in-sample


def on_plateau(results: list[dict]) -> bool:
    """A real edge does not vanish one step away; a lone peak is most likely luck."""
    if not results:
        return False
    ok = sum(1 for m in results if m["trades"] >= MIN_IS_TRADES // 2 and (m["profit_factor"] or 0) > 1)
    return ok / len(results) >= PLATEAU_SHARE


def required_significance(unseen_tests_before: int) -> float:
    """Each earlier look at the unseen period makes a lucky hit more likely, so the bar rises."""
    return 1 - (1 - scoring.MIN_SIGNIFICANCE) / (unseen_tests_before + 1)


def pick(rows: list[dict]) -> dict | None:
    """The in-sample winner: enough trades, profitable, then the highest profit factor."""
    ok = [r for r in rows if r["trades"] >= MIN_IS_TRADES and (r["profit_factor"] or 0) > 1 and r["net_profit"] > 0]
    return max(ok, key=lambda r: (r["profit_factor"], r["net_profit"])) if ok else None


def verdict(quality: dict, base_score: float, unseen_tests_before: int) -> tuple[str, list[str]]:
    """Candidate only when it passes the normal bar, the raised significance bar and beats the documented setting."""
    reasons = list(quality["reasons"])
    need = required_significance(unseen_tests_before)
    if quality["status"] == "PASS" and (quality["significance"] or 0) < need:
        reasons.append("not_significant_after_search")
    if quality["status"] == "PASS" and quality["score"] <= base_score:
        reasons.append("not_better_than_default")
    if quality["status"] == "REJECT":
        return "REJECT", reasons
    return ("CANDIDATE" if not reasons else "WATCH"), reasons


def _frame(db: Session, symbol: str) -> tuple[pd.DataFrame, Instrument]:
    exchange = get_settings().exchange
    df = market.candles_frame(db, exchange, symbol, "15m")
    row = db.get(InstrumentRow, (exchange, symbol))
    if df.empty or row is None:
        raise ValueError("no market data")
    return df, Instrument(symbol, row.qty_step, row.min_qty, row.min_notional, row.price_tick)


def _funding(db: Session, symbol: str) -> pd.Series:
    from vektor.modules.marketdata import derivatives

    return derivatives.frame(db, get_settings().exchange, symbol, "funding")


def in_sample(
    df: pd.DataFrame,
    inst: Instrument,
    strategy_id: str,
    changes: dict,
    market_kind: str = "spot",
    funding: pd.Series | None = None,
) -> dict:
    params = replace(registry.get(strategy_id).Params(), **changes)
    start, end = df.index[0], df.index[-1]
    split = start + (end - start) * TRAIN_SHARE
    kw = {"market": "perp", "max_leverage": RESEARCH_LEVERAGE, "funding": funding} if market_kind == "perp" else {}
    run = engine.run(
        engine.prepare(df), params, instrument=inst, initial=INITIAL, end=split, strategy=strategy_id, **kw
    )
    return scoring.trade_metrics([t.pnl for t in run.trades], INITIAL, (split - start) / pd.Timedelta(days=365))


def targets(db: Session, run_id: uuid.UUID) -> list[StrategyEvaluation]:
    rows = db.scalars(
        select(StrategyEvaluation)
        .where(StrategyEvaluation.run_id == run_id, StrategyEvaluation.score >= NEAR_SCORE)
        .order_by(StrategyEvaluation.score.desc())
    )
    # passing combinations are left alone: searching around a winner mostly finds luck
    return [r for r in rows if r.status in ("WATCH", "REJECT") and r.strategy_id in SPACE][:MAX_TARGETS]


def start(db: Session, run_id: uuid.UUID) -> int:
    """Queue the search that follows an evaluation run. Returns the number of experiments planned."""
    todo: list[list] = []
    rng = random.Random(run_id.int)  # noqa: S311 - reproducible choice of settings, not security
    for ev in targets(db, run_id):
        tried = set(
            db.scalars(
                select(DiscoveryExperiment.params_key).where(
                    DiscoveryExperiment.strategy_id == ev.strategy_id, DiscoveryExperiment.symbol == ev.symbol
                )
            )
        )
        chosen = variants(ev.strategy_id, tried, VARIANTS, rng)
        if chosen:
            todo += [[ev.symbol, ev.strategy_id, c] for c in chosen] + [[ev.symbol, ev.strategy_id, None]]
    if todo:
        queue.enqueue(db, KIND, {"run": str(run_id), "todo": todo}, max_attempts=1)
    return sum(1 for t in todo if t[2] is not None)


def explore(db: Session, run_id: uuid.UUID, symbol: str, strategy_id: str, changes: dict) -> DiscoveryExperiment:
    exp = DiscoveryExperiment(
        run_id=run_id,
        strategy_id=strategy_id,
        symbol=symbol,
        params=changes,
        params_key=key(changes),
        status="REJECTED_IN_SAMPLE",
        reasons=[],
        detail={},
    )
    try:
        df, inst = _frame(db, symbol)
        kind = long_market(db)
        m = in_sample(df, inst, strategy_id, changes, kind, _funding(db, symbol) if kind == "perp" else None)
        exp.detail = {"in_sample": m}
        if m["trades"] < MIN_IS_TRADES:
            exp.reasons = ["few_is_trades"]
        elif (m["profit_factor"] or 0) <= 1 or m["net_profit"] <= 0:
            exp.reasons = ["loses_in_sample"]
        else:
            exp.reasons = ["not_the_best_in_sample"]  # replaced when it wins the comparison
    except Exception as exc:  # noqa: BLE001 - stored as a failed experiment; the search goes on
        log.exception("experiment %s on %s failed", strategy_id, symbol)
        exp.status, exp.detail = "ERROR", {"error": f"{type(exc).__name__}: {exc}"[:300]}
    db.add(exp)
    db.flush()
    return exp


def decide(db: Session, run_id: uuid.UUID, symbol: str, strategy_id: str) -> DiscoveryExperiment | None:
    """Open the unseen period for the in-sample winner of this run, once."""
    exps = list(
        db.scalars(
            select(DiscoveryExperiment).where(
                DiscoveryExperiment.run_id == run_id,
                DiscoveryExperiment.strategy_id == strategy_id,
                DiscoveryExperiment.symbol == symbol,
                DiscoveryExperiment.status == "REJECTED_IN_SAMPLE",
            )
        )
    )
    best = pick([{**e.detail["in_sample"], "id": e.id} for e in exps if "in_sample" in e.detail])
    if best is None:
        return None
    exp = next(e for e in exps if e.id == best["id"])
    df, inst = _frame(db, symbol)
    kind = long_market(db)
    funding = _funding(db, symbol) if kind == "perp" else None
    around = [in_sample(df, inst, strategy_id, n, kind, funding) for n in neighbours(strategy_id, exp.params)]
    if not on_plateau(around):
        exp.reasons = ["isolated_peak"]
        exp.detail = {**exp.detail, "neighbours": around}
        db.flush()
        return exp
    before = db.scalar(
        select(func.count())
        .select_from(DiscoveryExperiment)
        .where(
            DiscoveryExperiment.strategy_id == strategy_id,
            DiscoveryExperiment.symbol == symbol,
            DiscoveryExperiment.unseen_tested.is_(True),
        )
    )
    base = db.scalar(
        select(StrategyEvaluation.score).where(
            StrategyEvaluation.run_id == run_id,
            StrategyEvaluation.strategy_id == strategy_id,
            StrategyEvaluation.symbol == symbol,
        )
    )
    result = evaluate(
        df,
        inst,
        strategy_id,
        replace(registry.get(strategy_id).Params(), **exp.params),
        funding=funding,
        market_kind=kind,
    )
    q = result["detail"]["quality"]
    exp.status, exp.reasons = verdict(q, float(base or 0), int(before or 0))
    exp.unseen_tested, exp.score = True, q["score"]
    exp.detail = {
        "in_sample": result["detail"]["in_sample"],
        "out_of_sample": result["detail"]["out_of_sample"],
        "quality": q,
        "base_score": float(base or 0),
        "required_significance": required_significance(int(before or 0)),
        "neighbours": around,
    }
    db.flush()
    return exp


@queue.handler(KIND)
def discover_job(db: Session, job: Job) -> None:
    run_id, todo = uuid.UUID(job.payload["run"]), list(job.payload["todo"])
    if not todo:
        return
    symbol, strategy_id, changes = todo[0]
    if changes is None:
        try:
            decide(db, run_id, symbol, strategy_id)
        except Exception:  # noqa: BLE001 - one failed decision must not stop the rest of the search
            db.rollback()
            log.exception("decision for %s on %s failed", strategy_id, symbol)
    else:
        explore(db, run_id, symbol, strategy_id, changes)
    db.commit()
    if todo[1:]:
        queue.enqueue(db, KIND, {"run": str(run_id), "todo": todo[1:]}, max_attempts=1)
    else:
        finish(db, run_id)
    db.commit()


def finish(db: Session, run_id: uuid.UUID) -> None:
    from vektor.modules.notify import texts
    from vektor.modules.notify.service import notify

    owner = admin_id(db)
    rows = list(db.scalars(select(DiscoveryExperiment).where(DiscoveryExperiment.run_id == run_id)))
    if owner is not None and rows:
        notify(db, owner, "research", texts.discovery_done(texts.locale(db, owner), rows))


def _row(e: DiscoveryExperiment) -> dict:
    d = e.detail or {}
    return {
        "id": str(e.id),
        "created_at": e.created_at.isoformat(),
        "strategy": e.strategy_id,
        "strategy_name": (
            registry.get(e.strategy_id).SPEC.name if e.strategy_id in registry.STRATEGIES else e.strategy_id
        ),  # the search covers long sides only (SPACE)
        "symbol": e.symbol,
        "params": e.params,
        "status": e.status,
        "reasons": e.reasons,
        "unseen_tested": e.unseen_tested,
        "score": e.score,
        "base_score": d.get("base_score"),
        "in_sample": {k: (d.get("in_sample") or {}).get(k) for k in ("trades", "net_profit", "profit_factor")},
        "out_of_sample": (
            {k: d["out_of_sample"].get(k) for k in ("trades", "net_profit", "profit_factor")}
            if "out_of_sample" in d
            else None
        ),
    }


@router.get("/research/discovery")
def discovery(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(DiscoveryExperiment).order_by(DiscoveryExperiment.created_at.desc()).limit(120)))
    by_status = select(DiscoveryExperiment.status, func.count()).group_by(DiscoveryExperiment.status)
    counts = {status: n for status, n in db.execute(by_status)}
    return {
        "counts": counts,
        "rows": [_row(e) for e in rows],
        "limits": {"targets": MAX_TARGETS, "variants": VARIANTS},
    }
