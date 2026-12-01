"""Periodic market data refresh, run by the worker. Public data only."""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.marketdata import service

log = logging.getLogger("vektor.marketdata")
# How far back the first sync of each timeframe reaches.
HISTORY_DAYS = {"15m": 400, "1h": 800, "4h": 1500, "1d": 3000, "1w": 3000, "5m": 30, "1m": 7}
SYNC_TIMEFRAMES = ("15m", "1h", "4h", "1d")


@queue.handler("marketdata.sync")
def sync_job(db: Session, job: Job) -> None:
    settings = get_settings()
    ex = service.client(settings.exchange)
    symbols = job.payload.get("symbols") or settings.symbols
    timeframes = job.payload.get("timeframes") or list(SYNC_TIMEFRAMES)
    service.sync_instruments(db, ex, symbols)
    db.commit()
    now = datetime.now(UTC)
    for symbol in symbols:
        for tf in timeframes:
            added = service.sync_candles(db, ex, symbol, tf, since=now - timedelta(days=HISTORY_DAYS[tf]), now=now)
            db.commit()
            log.info("synced %s %s: +%s", symbol, tf, added)
    # funding and open interest change every 4-8 h; a separate job so a failure there never delays the scan
    queue.enqueue(db, "marketdata.derivatives", {}, max_attempts=1)
    # new closed candles -> look for strategy candidates
    queue.enqueue(db, "signals.scan", {}, max_attempts=1)
    db.commit()
