"""Public derivatives data of the USDT perpetual futures: funding rate (every 8 h) and open interest (4 h).

Read-only market information: the spot bot does not trade futures because of it. Stored like candles: one row per
(exchange, symbol, metric, ts), never updated, fetched forward from the newest stored row.
"""

import logging
import time
from datetime import UTC, datetime
from decimal import Decimal

import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.marketdata import service
from vektor.modules.marketdata.models import DerivativesMetric

log = logging.getLogger("vektor.derivatives")
START = datetime(2022, 11, 1, tzinfo=UTC)  # same start as the candle history
PAGE = 200
MAX_PAGES = 60  # per metric and run; the first backfill finishes over a few runs
STEP_MS = {"funding": 8 * 3600_000, "oi": 4 * 3600_000}


def perp(symbol: str) -> str:
    """The linear perpetual that belongs to a spot pair: SOL/USDT -> SOL/USDT:USDT."""
    quote = symbol.split("/")[1]
    return f"{symbol}:{quote}"


def _fetch(ex, metric: str, symbol: str, since: int) -> list[tuple[int, float]]:
    for attempt in range(3):
        try:
            if metric == "funding":
                rows = ex.fetch_funding_rate_history(perp(symbol), since=since, limit=PAGE)
                return [(r["timestamp"], r["fundingRate"]) for r in rows if r.get("fundingRate") is not None]
            rows = ex.fetch_open_interest_history(perp(symbol), "4h", since=since, limit=PAGE)
            return [(r["timestamp"], r["openInterestAmount"]) for r in rows if r.get("openInterestAmount") is not None]
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3.0 * (attempt + 1))
    return []


def sync_metric(db: Session, ex, symbol: str, metric: str, now: datetime | None = None) -> int:
    """Fetch forward from the newest stored value. Returns the number of new rows."""
    now = now or datetime.now(UTC)
    newest = db.scalar(
        select(func.max(DerivativesMetric.ts)).where(
            DerivativesMetric.exchange == ex.id, DerivativesMetric.symbol == symbol, DerivativesMetric.metric == metric
        )
    )
    cursor = int(((newest or START).timestamp()) * 1000) + (1 if newest else 0)
    added = 0
    for _ in range(MAX_PAGES):
        limit = now.timestamp() * 1000
        rows = [(ts, v) for ts, v in _fetch(ex, metric, symbol, cursor) if cursor <= ts <= limit]
        if not rows:
            break
        values = [
            {
                "exchange": ex.id,
                "symbol": symbol,
                "metric": metric,
                "ts": datetime.fromtimestamp(ts / 1000, UTC),
                "value": Decimal(str(v)),
            }
            for ts, v in rows
        ]
        stmt = insert(DerivativesMetric).values(values).on_conflict_do_nothing()
        res = db.execute(stmt.returning(DerivativesMetric.ts))
        added += len(res.all())
        cursor = rows[-1][0] + 1
        if len(rows) < PAGE // 2 or cursor + STEP_MS[metric] > limit:
            break
    return added


def frame(db: Session, exchange: str, symbol: str, metric: str, start: datetime | None = None) -> pd.Series:
    q = select(DerivativesMetric.ts, DerivativesMetric.value).where(
        DerivativesMetric.exchange == exchange, DerivativesMetric.symbol == symbol, DerivativesMetric.metric == metric
    )
    if start is not None:
        q = q.where(DerivativesMetric.ts >= start)
    rows = db.execute(q.order_by(DerivativesMetric.ts)).all()
    return pd.Series([float(v) for _, v in rows], index=pd.DatetimeIndex([t for t, _ in rows]), name=metric)


@queue.handler("marketdata.derivatives")
def sync_job(db: Session, job: Job) -> None:
    settings = get_settings()
    ex = service.client(settings.exchange)
    for symbol in settings.symbols:
        for metric in ("funding", "oi"):
            try:
                added = sync_metric(db, ex, symbol, metric)
                db.commit()
                log.info("derivatives %s %s: +%s", symbol, metric, added)
            except Exception:  # noqa: BLE001 - one missing series must not stop the others
                db.rollback()
                log.warning("derivatives %s %s failed", symbol, metric, exc_info=True)
