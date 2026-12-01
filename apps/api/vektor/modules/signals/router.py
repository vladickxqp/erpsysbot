from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.modules.analysis import service as analysis
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated
from vektor.modules.signals.models import TradingSignal
from vektor.modules.strategy import assessment, registry

router = APIRouter()


def _signal(s: TradingSignal) -> dict:
    return {
        "id": str(s.id),
        "symbol": s.symbol,
        "strategy": s.strategy_id,
        "strategy_version": s.strategy_version,
        "timeframe": s.timeframe,
        "direction": s.direction,
        "candle_time": s.candle_time.isoformat(),
        "created_at": s.created_at.isoformat(),
        "entry": str(s.entry),
        "stop": str(s.stop),
        "take": str(s.take),
        "rr_after_costs": round(s.rr_after_costs, 2),
        "regime": s.regime,
        "regime_confidence": s.regime_confidence,
        "checks": s.checks,
        "status": s.status,
        "resolved_at": s.resolved_at.isoformat() if s.resolved_at else None,
        "result_r": s.result_r,
    }


@router.get("/market/overview")
def overview(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    return analysis.overview(db)


@router.get("/signals")
def signals(
    symbol: str | None = None,
    strategy: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    auth: Authenticated = Depends(current),
    db: Session = Depends(get_db),
):
    q = select(TradingSignal).where(TradingSignal.exchange == get_settings().exchange)
    if symbol:
        q = q.where(TradingSignal.symbol == symbol)
    if strategy:
        q = q.where(TradingSignal.strategy_id == strategy)
    rows = db.scalars(q.order_by(TradingSignal.candle_time.desc()).limit(limit)).all()
    return [_signal(s) for s in rows]


@router.get("/signals/stats")
def signal_stats(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    """Live (forward) record of every strategy's signals: the honest test that no backtest can replace."""
    rows = db.execute(
        select(
            TradingSignal.strategy_id,
            TradingSignal.status,
            func.count(),
            func.coalesce(func.sum(TradingSignal.result_r), 0.0),
        ).group_by(TradingSignal.strategy_id, TradingSignal.status)
    ).all()
    out = {
        sid: {
            "name": m.SPEC.name,
            "version": m.SPEC.version,
            "open": 0,
            "hit_take": 0,
            "hit_stop": 0,
            "expired": 0,
            "sum_r": 0.0,
        }
        for sid, m in registry.STRATEGIES.items()
    }
    for sid, status, count, sum_r in rows:
        if sid in out:
            out[sid][status] = count
            out[sid]["sum_r"] += float(sum_r)
    return out


@router.get("/strategies")
def strategies(auth: Authenticated = Depends(current)):
    return [
        {
            "id": m.SPEC.id,
            "version": m.SPEC.version,
            "name": m.SPEC.name,
            "timeframes": list(m.SPEC.timeframes),
            "regimes": list(m.SPEC.regimes),
            "description": m.SPEC.description,
            "assessment": assessment.for_strategy(m.SPEC.id),
        }
        for m in registry.STRATEGIES.values()
    ]
