"""Worker process: `python -m vektor.jobs.worker`. One job at a time to keep memory low."""

import logging
import signal
import time
from datetime import UTC, datetime

from vektor.core import ratelimit
from vektor.core.config import get_settings
from vektor.core.db import new_session
from vektor.jobs import queue
from vektor.registry import load_modules

log = logging.getLogger("vektor.worker")
_stop = False


def _handle_stop(*_):
    global _stop
    _stop = True


def schedule_market_sync() -> None:
    """One market data refresh at a time: skip if one is still queued or running."""
    from sqlalchemy import select

    from vektor.jobs.models import Job

    with new_session() as db:
        busy = db.scalar(
            select(Job.id).where(Job.kind == "marketdata.sync", Job.status.in_(("queued", "running"))).limit(1)
        )
        if busy is None:
            queue.enqueue(db, "marketdata.sync", {}, max_attempts=1)
            db.commit()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs may contain tokens
    load_modules()
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    log.info("worker started, job kinds: %s", sorted(queue.HANDLERS) or "none")
    last_housekeeping = 0.0
    last_market_sync = 0.0
    last_poll = 0.0
    last_beat = 0.0
    last_sentiment = 0.0
    done_jobs = 0
    report_day = None
    while not _stop:
        if time.monotonic() - last_poll > 5:
            last_poll = time.monotonic()
            try:
                with new_session() as db:
                    from vektor.modules.notify.service import poll_once

                    poll_once(db)
                    db.commit()
            except Exception:  # noqa: BLE001 - Telegram may be unreachable; trading must go on
                log.warning("telegram poll failed", exc_info=True)
        now_utc = datetime.now(UTC)
        if now_utc.hour == get_settings().daily_report_hour_utc and report_day != now_utc.date():
            report_day = now_utc.date()
            with new_session() as db:
                queue.enqueue(db, "notify.daily_report", {}, max_attempts=1)
                db.commit()
        if time.monotonic() - last_market_sync > get_settings().market_sync_minutes * 60:
            schedule_market_sync()
            last_market_sync = time.monotonic()
        if time.monotonic() - last_sentiment > 3600:
            last_sentiment = time.monotonic()
            with new_session() as db:
                queue.enqueue(db, "sentiment.fng", {}, max_attempts=2)
                db.commit()
        if time.monotonic() - last_housekeeping > 600:
            with new_session() as db:
                queue.recover_stale(db)
                ratelimit.prune(db)
                db.commit()
            last_housekeeping = time.monotonic()
        if time.monotonic() - last_beat > 30:
            last_beat = time.monotonic()
            try:
                from vektor.modules.admin.service import beat

                with new_session() as db:
                    beat(db, "worker", {"jobs_done": done_jobs})
                    db.commit()
            except Exception:  # noqa: BLE001 - the database may be restarting
                log.warning("heartbeat failed", exc_info=True)
        try:
            busy = queue.run_one()
            done_jobs += int(bool(busy))
        except Exception:  # noqa: BLE001 - the database may be restarting; keep the worker alive
            log.exception("worker loop error")
            busy = False
        if not busy:
            time.sleep(2)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
