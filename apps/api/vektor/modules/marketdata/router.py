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


def _live(symbol: str, tf: str, limit: int) -> dict:
    """A coin that is not tracked: candles come from the exchange right now and are not stored."""
    ex = service.client()
    try:
        known = service.is_spot_usdt(ex, symbol)
    except Exception as exc:  # noqa: BLE001 - exchange unreachable
        raise AppError("market_unavailable", 503) from exc
    if not known:
        raise AppError("unknown_symbol", 404)
    try:
        rows = service.live_candles(ex, symbol, tf, limit)
    except Exception as exc:  # noqa: BLE001
        raise AppError("market_unavailable", 503) from exc
    return {
        "symbol": symbol,
        "timeframe": tf,
        "source": "live",
        "last_sync_at": None,
        "last_error": None,
        "candles": [[int(r[0] // 1000), r[1], r[2], r[3], r[4], r[5]] for r in rows],
    }


@router.get("/market/tickers")
def tickers(auth: Authenticated = Depends(current)):
    """All USDT spot pairs of the exchange with price, 24 h change and volume, for the coin search."""
    try:
        rows = service.all_tickers(service.client())
    except Exception as exc:  # noqa: BLE001 - exchange unreachable
        raise AppError("market_unavailable", 503) from exc
    return {"tracked": get_settings().symbols, "rows": rows}


@router.get("/market/candles")
def candles(
    symbol: str,
    tf: str = Query("1h"),
    limit: int = Query(300, ge=10, le=1500),
    auth: Authenticated = Depends(current),
    db: Session = Depends(get_db),
):
    if tf not in service.TIMEFRAMES:
        raise AppError("unknown_timeframe", 422)
    if symbol not in get_settings().symbols:
        return _live(symbol, tf, limit)
    ex = get_settings().exchange
    df = service.candles_frame(db, ex, symbol, tf, limit=limit)
    meta = db.get(MarketDataMeta, (ex, symbol, tf))
    return {
        "symbol": symbol,
        "timeframe": tf,
        "source": meta.source if meta else None,
        "last_sync_at": meta.last_sync_at.isoformat() if meta else None,
        "last_error": meta.last_error if meta else None,
        "candles": [[int(ts.timestamp()), r.open, r.high, r.low, r.close, r.volume] for ts, r in df.iterrows()],
    }
