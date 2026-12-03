"""Public market data from the exchange (no API keys): instruments, closed candles, tickers.

The exchange client is injected so tests run without network. Prices come only from the exchange, not from AI.
"""

import logging
import threading
import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Protocol

import pandas as pd
from sqlalchemy import func, select, text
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
    def fetch_ohlcv(self, symbol: str, timeframe: str, since: int | None = None, limit: int | None = None) -> list: ...
    def fetch_ticker(self, symbol: str) -> dict: ...


_clients: dict[str, ExchangeClient] = {}
_clients_lock = threading.Lock()


def client(exchange_id: str | None = None) -> ExchangeClient:
    """One shared public client per exchange: its market list is loaded once, not on every request."""
    import ccxt

    exchange_id = exchange_id or get_settings().exchange
    with _clients_lock:
        ex = _clients.get(exchange_id)
        if ex is None:
            cls = getattr(ccxt, exchange_id)
            ex = cls({"enableRateLimit": True, "timeout": 20_000, "options": {"defaultType": "spot"}})
            _clients[exchange_id] = ex
    return ex


def warm_up() -> None:
    """Load the market list and the tickers in the background right after start, so no visitor waits for it."""
    try:
        ex = client()
        ex.load_markets()
        tickers(ex, get_settings().symbols, max_age=0)
    except Exception:  # noqa: BLE001 - the first request then loads them itself
        log.warning("market warm-up failed", exc_info=True)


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
            insert(Instrument).values(row).on_conflict_do_update(index_elements=["exchange", "symbol"], set_=row)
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


def _fetch_with_retry(
    ex: ExchangeClient, symbol: str, timeframe: str, since: int, attempts: int = 3, pause: float = 3.0
) -> list:
    """Exchanges sometimes answer with a transient error; try again a few times before giving up."""
    for attempt in range(attempts):
        try:
            return ex.fetch_ohlcv(symbol, timeframe, since=since, limit=PAGE)
        except Exception:
            if attempt == attempts - 1:
                raise
            time.sleep(pause * (attempt + 1))
    return []


def _store_range(
    db: Session,
    ex: ExchangeClient,
    symbol: str,
    timeframe: str,
    cursor: int,
    stop: int | None,
    now: datetime,
    max_pages: int,
) -> tuple[int, datetime | None]:
    """Fetch closed candles from `cursor` (ms) forward until `stop` (ms), the present, or an empty page."""
    added, last_ts = 0, None
    step = TIMEFRAMES[timeframe] * 60_000
    for _ in range(max_pages):
        if stop is not None and cursor >= stop:
            break
        rows = check_rows(closed_only(_fetch_with_retry(ex, symbol, timeframe, cursor), timeframe, now))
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
        cursor = rows[-1][0] + step
        if len(rows) < PAGE // 2:
            break
    return added, last_ts


def find_gaps(db: Session, exchange: str, symbol: str, timeframe: str) -> list[tuple[datetime, datetime]]:
    """Missing stretches inside a stored series: (first missing candle time, next stored candle time)."""
    step = timedelta(minutes=TIMEFRAMES[timeframe])
    rows = db.execute(
        text(
            "SELECT prev, ts FROM (SELECT ts, lag(ts) OVER (ORDER BY ts) AS prev FROM candles "
            "WHERE exchange = :ex AND symbol = :sym AND timeframe = :tf) t "
            "WHERE prev IS NOT NULL AND ts - prev > make_interval(mins => :m) ORDER BY ts"
        ),
        {"ex": exchange, "sym": symbol, "tf": timeframe, "m": TIMEFRAMES[timeframe]},
    ).all()
    return [(prev + step, ts) for prev, ts in rows]


def sync_candles(
    db: Session,
    ex: ExchangeClient,
    symbol: str,
    timeframe: str,
    since: datetime | None = None,
    now: datetime | None = None,
    max_pages: int = 400,
    max_gaps: int = 10,
) -> int:
    """Store closed candles: first the missing past back to `since` (backfill), then everything after the last
    stored candle. Re-running never duplicates. Returns the number of rows added."""
    now = now or datetime.now(UTC)
    step = timedelta(minutes=TIMEFRAMES[timeframe])
    meta = db.get(MarketDataMeta, (ex.id, symbol, timeframe))
    first_ts = db.scalar(
        select(func.min(Candle.ts)).where(
            Candle.exchange == ex.id, Candle.symbol == symbol, Candle.timeframe == timeframe
        )
    )
    last_ts = meta.last_candle_ts if meta else None
    added, error = 0, None
    try:
        if since is not None and first_ts is not None and since < first_ts:
            n, _ = _store_range(
                db,
                ex,
                symbol,
                timeframe,
                int(since.timestamp() * 1000),
                int(first_ts.timestamp() * 1000),
                now,
                max_pages,
            )
            added += n
        start = last_ts + step if last_ts is not None else (since or now - step * PAGE)
        n, newest = _store_range(db, ex, symbol, timeframe, int(start.timestamp() * 1000), None, now, max_pages)
        added += n
        if newest is not None and (last_ts is None or newest > last_ts):
            last_ts = newest
        for gap_start, gap_end in find_gaps(db, ex.id, symbol, timeframe)[:max_gaps]:
            n, _ = _store_range(
                db,
                ex,
                symbol,
                timeframe,
                int(gap_start.timestamp() * 1000),
                int(gap_end.timestamp() * 1000),
                now,
                max_pages,
            )
            added += n
    except Exception as exc:  # noqa: BLE001 - recorded and shown, the next sync tries again
        error = f"{type(exc).__name__}: {exc}"[:200]
        log.warning("candle sync %s %s %s failed: %s", ex.id, symbol, timeframe, error)
        last_ts = db.scalar(
            select(func.max(Candle.ts)).where(
                Candle.exchange == ex.id, Candle.symbol == symbol, Candle.timeframe == timeframe
            )
        )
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
    data = _ticker_data(ex.fetch_ticker(symbol))
    _ticker_cache[key] = (time.monotonic(), data)
    return data


def tickers(ex: ExchangeClient, symbols: list[str], max_age: float = 15.0) -> dict[str, dict]:
    """Several tickers in one request (falls back to one request per symbol); same cache as ticker()."""
    now = time.monotonic()
    out, missing = {}, []
    for s in symbols:
        hit = _ticker_cache.get((ex.id, s))
        if hit and now - hit[0] < max_age:
            out[s] = hit[1]
        else:
            missing.append(s)
    if missing:
        try:
            raw = ex.fetch_tickers(missing)
        except Exception:  # noqa: BLE001 - some exchanges or test doubles only offer single tickers
            raw = {}
        for s in missing:
            if s in raw:
                out[s] = _ticker_data(raw[s])
                _ticker_cache[(ex.id, s)] = (time.monotonic(), out[s])
            else:
                out[s] = ticker(ex, s, max_age=0)
    return out


def _ticker_data(t: dict) -> dict:
    return {
        "last": t.get("last"),
        "bid": t.get("bid"),
        "ask": t.get("ask"),
        "change_pct": t.get("percentage"),
        "quote_volume": t.get("quoteVolume"),
        "high": t.get("high"),
        "low": t.get("low"),
        "time": datetime.fromtimestamp(t["timestamp"] / 1000, UTC).isoformat() if t.get("timestamp") else None,
    }


def prune_old(db: Session, keep_days: dict[str, int]) -> None:
    """Short timeframes are kept for a limited time; daily and weekly candles forever."""
    for tf, days in keep_days.items():
        db.execute(
            text("DELETE FROM candles WHERE timeframe = :tf AND ts < now() - make_interval(days => :d)"),
            {"tf": tf, "d": days},
        )


# every USDT spot pair of the exchange, for the coin search: one request for all, kept 30 seconds
_all_cache: tuple[float, list[dict]] | None = None
_live_cache: dict[tuple[str, str], tuple[float, list]] = {}
ALL_MAX_AGE = 30.0
LIVE_MAX_AGE = 60.0


def all_tickers(ex: ExchangeClient, max_age: float = ALL_MAX_AGE) -> list[dict]:
    global _all_cache
    now = time.monotonic()
    if _all_cache is not None and now - _all_cache[0] < max_age:
        return _all_cache[1]
    markets = ex.load_markets()
    rows = []
    for symbol, t in ex.fetch_tickers().items():
        m = markets.get(symbol)
        if not m or not m.get("spot") or m.get("quote") != "USDT" or m.get("active") is False:
            continue
        rows.append(
            {
                "symbol": symbol,
                "base": m.get("base"),
                "last": t.get("last"),
                "change_pct": t.get("percentage"),
                "quote_volume": t.get("quoteVolume"),
            }
        )
    rows.sort(key=lambda r: r["quote_volume"] or 0, reverse=True)
    _all_cache = (now, rows)
    return rows


def is_spot_usdt(ex: ExchangeClient, symbol: str) -> bool:
    m = ex.load_markets().get(symbol)
    return bool(m and m.get("spot") and m.get("quote") == "USDT")


def live_candles(ex: ExchangeClient, symbol: str, timeframe: str, limit: int) -> list:
    """Candles straight from the exchange for a coin that is not stored (chart only), kept a minute."""
    key = (symbol, timeframe)
    hit = _live_cache.get(key)
    if hit is not None and time.monotonic() - hit[0] < LIVE_MAX_AGE:
        return hit[1][-limit:]
    rows = ex.fetch_ohlcv(symbol, timeframe, limit=min(limit, 1000))
    if len(_live_cache) > 200:
        _live_cache.clear()
    _live_cache[key] = (time.monotonic(), rows)
    return rows
