"""Backtests requested from the interface, run by the worker on stored candles."""

import math
import uuid
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vektor.core import ratelimit
from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.core.errors import AppError, not_found
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.backtest import engine
from vektor.modules.backtest.models import BacktestRun
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated
from vektor.modules.marketdata import service as market
from vektor.modules.marketdata.models import Instrument as InstrumentRow
from vektor.modules.risk.manager import Instrument
from vektor.modules.strategy import registry

MAX_RUNNING = 1
EQUITY_POINTS = 400


def _json(value):
    """Plain JSON values for JSONB: numpy numbers become floats, NaN and infinity become null."""
    if isinstance(value, dict):
        return {str(k): _json(v) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_json(v) for v in value]
    if isinstance(value, bool | int | str) or value is None:
        return value
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    return f if math.isfinite(f) else None


def run_backtest(db: Session, run: BacktestRun) -> dict:
    settings = get_settings()
    start = datetime.now(UTC) - timedelta(days=365 * run.years)
    df = market.candles_frame(db, settings.exchange, run.symbol, "15m", start=start)
    row = db.get(InstrumentRow, (settings.exchange, run.symbol))
    if len(df) < 96 * 90 or row is None:
        raise AppError("not_enough_data", 422)
    module = registry.get(run.strategy_id)
    params = replace(module.Params(), fee_rate=run.fee_rate, slippage_rate=run.slippage_rate)
    inst = Instrument(run.symbol, row.qty_step, row.min_qty, row.min_notional, row.price_tick)
    prep = engine.prepare(df)
    split = df.index[0] + (df.index[-1] - df.index[0]) * run.train_share
    out: dict = {
        "data": {
            "from": str(df.index[0]),
            "to": str(df.index[-1]),
            "candles": len(df),
            "split": str(split),
            "problems": engine.validate(df),
        },
        "params": asdict(params),
    }
    full = engine.run(prep, params, instrument=inst, strategy=run.strategy_id)
    for name, s, e in (("in_sample", None, split), ("out_of_sample", split, None)):
        r = engine.run(prep, params, instrument=inst, start=s, end=e, strategy=run.strategy_id)
        out[name] = {**r.metrics, "signals": r.signals, "refused": r.refused}
    step = max(1, len(full.equity) // EQUITY_POINTS)
    out["equity"] = [[t, round(v, 4)] for t, v in full.equity[::step]]
    out["trades"] = [asdict(t) for t in full.trades[-300:]]
    return _json(out)


@queue.handler("backtest.run")
def backtest_job(db: Session, job: Job) -> None:
    run = db.get(BacktestRun, uuid.UUID(job.payload["run_id"]))
    if run is None:
        return
    run.status = "running"
    db.commit()
    try:
        run.result = run_backtest(db, run)
        run.status, run.error = "done", None
    except Exception as exc:
        db.rollback()
        run = db.get(BacktestRun, run.id)
        run.status = "failed"
        run.error = exc.code if isinstance(exc, AppError) else type(exc).__name__
        db.commit()
        raise queue.Permanent(run.error) from exc


router = APIRouter()


class BacktestIn(BaseModel):
    strategy: str
    symbol: str
    years: int = Field(default=2, ge=1, le=4)
    fee_rate: float = Field(default=0.001, ge=0, le=0.01)
    slippage_rate: float = Field(default=0.0005, ge=0, le=0.01)
    train_share: float = Field(default=0.6, ge=0.3, le=0.9)


def _brief(r: BacktestRun, with_result: bool = False) -> dict:
    out = {
        "id": str(r.id),
        "strategy": r.strategy_id,
        "strategy_version": r.strategy_version,
        "symbol": r.symbol,
        "years": r.years,
        "fee_rate": r.fee_rate,
        "slippage_rate": r.slippage_rate,
        "train_share": r.train_share,
        "status": r.status,
        "error": r.error,
        "created_at": r.created_at.isoformat(),
    }
    if r.result:
        ins, oos = r.result.get("in_sample", {}), r.result.get("out_of_sample", {})
        out["summary"] = {
            "is_trades": ins.get("trades"),
            "is_pf": ins.get("profit_factor"),
            "is_net": ins.get("net_profit"),
            "oos_trades": oos.get("trades"),
            "oos_pf": oos.get("profit_factor"),
            "oos_net": oos.get("net_profit"),
        }
    if with_result:
        out["result"] = r.result
    return out


@router.post("/backtests", status_code=202)
def create(data: BacktestIn, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    if data.strategy not in registry.STRATEGIES or data.symbol not in get_settings().symbols:
        raise AppError("invalid_input", 422)
    ratelimit.hit(db, f"backtest:{auth.user.id}", limit=20, window_seconds=3600)
    db.commit()
    busy = db.scalar(
        select(func.count()).where(BacktestRun.owner_id == auth.user.id, BacktestRun.status.in_(("queued", "running")))
    )
    if busy >= MAX_RUNNING:
        raise AppError("backtest_busy", 429)
    run = BacktestRun(
        owner_id=auth.user.id,
        strategy_id=data.strategy,
        strategy_version=registry.get(data.strategy).SPEC.version,
        symbol=data.symbol,
        years=data.years,
        fee_rate=data.fee_rate,
        slippage_rate=data.slippage_rate,
        train_share=data.train_share,
    )
    db.add(run)
    db.flush()
    queue.enqueue(db, "backtest.run", {"run_id": str(run.id)}, owner_id=auth.user.id, max_attempts=1)
    return _brief(run)


@router.get("/backtests")
def list_runs(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    rows = db.scalars(
        select(BacktestRun)
        .where(BacktestRun.owner_id == auth.user.id)
        .order_by(BacktestRun.created_at.desc())
        .limit(50)
    )
    return [_brief(r) for r in rows]


@router.get("/backtests/{run_id}")
def get_run(run_id: uuid.UUID, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    r = db.get(BacktestRun, run_id)
    if r is None or r.owner_id != auth.user.id:
        raise not_found()
    return _brief(r, with_result=True)
