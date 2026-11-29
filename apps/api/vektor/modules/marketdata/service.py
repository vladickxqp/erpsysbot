"""Public market data from the exchange (no API keys): instruments, closed candles, tickers.

The exchange client is injected so tests run without network. Prices come only from the exchange, not from AI.
"""

import logging
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Protocol

import pandas as pd
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.core.db import utcnow
from vektor.modules.marketdata.models import Candle, Instrument, MarketDataMeta

log = logging.getLogger("vektor.marketdata")
TIMEFRAMES = {"1m": 1, "5m": 5, "15m": 15, "1h": 60, "4h": 240, "1d": 1440, "1w": 10080}
PAGE = 1000


class ExchangeClient(Protocol):
    id: str

    def load_markets(self) -> dict: ...
    def fetch_ohlcv(
        self, symbol: str, timeframe: str, since: int | None = None, limit: int | None = None
    ) -> list: ...
    def fetch_ticker(self, symbol: str) -> dict: ...


def client(exchange_id: str | None = None) -> ExchangeClient:
    import ccxt

    exchange_id = exchange_id or get_settings().exchange
    cls = getattr(ccxt, exchange_id)
    return cls({"enableRateLimit": True, "timeout": 20_000, "options": {"defaultType": "spot"}})


def _dec(value) -> Decimal:
    return Decimal(str(value)) if value is not None else Decimal(0)


def sync_instruments(db: Session, ex: ExchangeClient, symbols: list[str]) -> list[Instrument]:
    markets = ex.load_markets()
    out = []
    for symbol in symbols:
        m = markets.get(symbol)
        if not m or not m.get("spot") or m.get("active") is False:
            raise ValueError(f"{symbol} is not an active spot market on {ex.id}")
        precision, limits = m.get("precision", {}), m.get("limits", {})
        row = {
            "exchange": ex.id,
            "symbol": symbol,
            "base": m["base"],
            "quote": m["quote"],
            # ccxt reports precision as tick sizes for Bybit (TICK_SIZE mode)
            "qty_step": _dec(precision.get("amount")),
            "min_qty": _dec((limits.get("amount") or {}).get("min")),
            "min_notional": _dec((limits.get("cost") or {}).get("min")),
            "price_tick": _dec(precision.get("price")),
            "updated_at": utcnow(),
        }
        db.execute(
            insert(Instrument)
            .values(row)
            .on_conflict_do_update(index_elements=["exchange", "symbol"], set_=row)
        )
        out.append(db.get(Instrument, (ex.id, symbol)))
    return out


def closed_only(rows: list, timeframe: str, now: datetime) -> list:
    """Drop candles that have not closed yet; exchanges return the running candle as the last row."""
    span = TIMEFRAMES[timeframe] * 60_000
    cutoff = int(now.timestamp() * 1000)
    return [r for r in rows if r[0] + span <= cutoff]


def check_rows(rows: list) -> list:
    """Remove malformed candles (non-positive prices, high < low, None) and keep strictly increasing time."""
    good, last = [], -1
    for r in rows:
        if len(r) < 6 or any(v is None for v in r[:6]):
            continue
        ts, o, h, lo, c, v = r[:6]
        if min(o, h, lo, c) <= 0 or h < max(o, c) or lo > min(o, c) or v < 0 or ts <= last:
            continue
        good.append(r)
        last = ts
    return good


def sync_candles(
    db: Session,
    ex: ExchangeClient,
    symbol: str,
    timeframe: str,
    since: datetime | None = None,
    now: datetime | None = None,
    max_pages: int = 200,
) -> int:
    """Fetch closed candles after the last stored one (or from `since`) and store them. Returns rows added."""
    now = now or datetime.now(UTC)
    meta = db.get(MarketDataMeta, (ex.id, symbol, timeframe))
    start = since
    if meta and meta.last_candle_ts and (since is None or meta.last_candle_ts >= since):
        start = meta.last_candle_ts + timedelta(minutes=TIMEFRAMES[timeframe])
    if start is None:
        start = now - timedelta(minutes=TIMEFRAMES[timeframe] * PAGE)
    cursor = int(start.timestamp() * 1000)
    added, last_ts, error = 0, meta.last_candle_ts if meta else None, None
    try:
        for _ in range(max_pages):
            rows = check_rows(
                closed_only(ex.fetch_ohlcv(symbol, timeframe, since=cursor, limit=PAGE), timeframe, now)
            )
            rows = [r for r in rows if r[0] >= cursor]
            if not rows:
                break
            values = [
                {
                    "exchange": ex.id,
                    "symbol": symbol,
                    "timeframe": timeframe,
                    "ts": datetime.fromtimestamp(r[0] / 1000, UTC),
                    "open": _dec(r[1]),
                    "high": _dec(r[2]),
                    "low": _dec(r[3]),
                    "close": _dec(r[4]),
                    "volume": _dec(r[5]),
                }
                for r in rows
            ]
            # RETURNING counts what was really inserted (rowcount is -1 for batched inserts)
            inserted = db.execute(insert(Candle).values(values).on_conflict_do_nothing().returning(Candle.ts))
            added += len(inserted.all())
            last_ts = values[-1]["ts"]
            cursor = rows[-1][0] + TIMEFRAMES[timeframe] * 60_000
            if len(rows) < PAGE // 2:
                break
    except Exception as exc:  # noqa: BLE001 - recorded and shown, the next sync tries again
        error = f"{type(exc).__name__}: {exc}"[:200]
        log.warning("candle sync %s %s %s failed: %s", ex.id, symbol, timeframe, error)
    row = {
        "exchange": ex.id,
        "symbol": symbol,
        "timeframe": timeframe,
        "last_candle_ts": last_ts,
        "last_sync_at": utcnow(),
        "last_error": error,
        "source": f"{ex.id} REST (public)",
    }
    db.execute(
        insert(MarketDataMeta)
        .values(row)
        .on_conflict_do_update(index_elements=["exchange", "symbol", "timeframe"], set_=row)
    )
    return added


def candles_frame(
    db: Session,
    exchange: str,
    symbol: str,
    timeframe: str,
    start: datetime | None = None,
    end: datetime | None = None,
    limit: int | None = None,
) -> pd.DataFrame:
    q = select(Candle.ts, Candle.open, Candle.high, Candle.low, Candle.close, Candle.volume).where(
        Candle.exchange == exchange, Candle.symbol == symbol, Candle.timeframe == timeframe
    )
    if start is not None:
        q = q.where(Candle.ts >= start)
    if end is not None:
        q = q.where(Candle.ts < end)
    if limit:
        q = q.order_by(Candle.ts.desc()).limit(limit)
    rows = db.execute(q).all()
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    if df.empty:
        return df.set_index(pd.DatetimeIndex([], tz="UTC", name="ts"))
    df = df.astype({c: float for c in ["open", "high", "low", "close", "volume"]})
    df["ts"] = pd.to_datetime(df["ts"], utc=True)
    return df.set_index("ts").sort_index()


_ticker_cache: dict[tuple[str, str], tuple[float, dict]] = {}


def ticker(ex: ExchangeClient, symbol: str, max_age: float = 15.0) -> dict:
    """Last price, bid/ask, 24h change and volume; cached briefly to spare the exchange's rate limit."""
    key = (ex.id, symbol)
    hit = _ticker_cache.get(key)
    if hit and time.monotonic() - hit[0] < max_age:
        return hit[1]
    t = ex.fetch_ticker(symbol)
    data = {
        "last": t.get("last"),
        "bid": t.get("bid"),
        "ask": t.get("ask"),
        "change_pct": t.get("percentage"),
        "quote_volume": t.get("quoteVolume"),
        "high": t.get("high"),
        "low": t.get("low"),
        "time": datetime.fromtimestamp(t["timestamp"] / 1000, UTC).isoformat()
        if t.get("timestamp")
        else None,
    }
    _ticker_cache[key] = (time.monotonic(), data)
    return data


def prune_old(db: Session, keep_days: dict[str, int]) -> None:
    """Short timeframes are kept for a limited time; daily and weekly candles forever."""
    for tf, days in keep_days.items():
        db.execute(
            text("DELETE FROM candles WHERE timeframe = :tf AND ts < now() - make_interval(days => :d)"),
            {"tf": tf, "d": days},
        )
