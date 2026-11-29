from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.core.errors import AppError
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated
from vektor.modules.marketdata import service
from vektor.modules.marketdata.models import Instrument, MarketDataMeta

router = APIRouter()


def _symbol(symbol: str) -> str:
    if symbol not in get_settings().symbols:
        raise AppError("unknown_symbol", 404)
    return symbol


@router.get("/market/instruments")
def instruments(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    ex = get_settings().exchange
    rows = db.scalars(select(Instrument).where(Instrument.exchange == ex)).all()
    return [
        {
            "symbol": r.symbol,
            "base": r.base,
            "quote": r.quote,
            "qty_step": str(r.qty_step),
            "min_qty": str(r.min_qty),
            "min_notional": str(r.min_notional),
            "price_tick": str(r.price_tick),
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]


@router.get("/market/candles")
def candles(
    symbol: str,
    tf: str = Query("1h"),
    limit: int = Query(300, ge=10, le=1500),
    auth: Authenticated = Depends(current),
    db: Session = Depends(get_db),
):
    symbol = _symbol(symbol)
    if tf not in service.TIMEFRAMES:
        raise AppError("unknown_timeframe", 422)
    ex = get_settings().exchange
    df = service.candles_frame(db, ex, symbol, tf, limit=limit)
    meta = db.get(MarketDataMeta, (ex, symbol, tf))
    return {
        "symbol": symbol,
        "timeframe": tf,
        "source": meta.source if meta else None,
        "last_sync_at": meta.last_sync_at.isoformat() if meta else None,
        "last_error": meta.last_error if meta else None,
        "candles": [
            [int(ts.timestamp()), r.open, r.high, r.low, r.close, r.volume] for ts, r in df.iterrows()
        ],
    }
