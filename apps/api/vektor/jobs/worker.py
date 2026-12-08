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


BOT_TICK_SECONDS = 120  # open positions are watched on their own timer, not only after a market data refresh


def schedule_once(kind: str) -> None:
    """One job of this kind at a time: skip if one is still queued or running."""
    from sqlalchemy import select

    from vektor.jobs.models import Job

    with new_session() as db:
        busy = db.scalar(select(Job.id).where(Job.kind == kind, Job.status.in_(("queued", "running"))).limit(1))
        if busy is None:
            queue.enqueue(db, kind, {}, max_attempts=1)
            db.commit()


def report_due(db, now: datetime) -> bool:
    """The daily report goes out once per UTC day, at the set hour or as soon as the worker runs after it.

    A laptop that sleeps through the exact hour must not lose the report; the queue is the record of what was sent.
    """
    from sqlalchemy import select

    from vektor.jobs.models import Job

    hour = get_settings().daily_report_hour_utc
    if now.hour < hour:
        return False
    since = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    sent = db.scalar(select(Job.id).where(Job.kind == "notify.daily_report", Job.created_at >= since).limit(1))
    return sent is None


PING_SECONDS = 300


def ping_outside() -> bool:
    """Tell the outside watcher that the worker loop is alive. Only https, short timeout, never raises."""
    url = get_settings().healthcheck_url.strip()
    if not url.startswith("https://"):
        return False
    import httpx

    try:
        httpx.get(url, timeout=5.0)
    except httpx.HTTPError:
        log.info("outside ping failed")
        return False
    return True


GAP_NOTICE_MINUTES = 20


def _active_owners(db) -> list:
    from sqlalchemy import or_, select

    from vektor.modules.bot.models import Bot, Position

    holding = select(Position.owner_id).where(Position.status.in_(("open", "opening")))
    return list(
        db.scalars(
            select(Bot.owner_id).where(or_(Bot.status.in_(("RUNNING", "RISK_LOCKED")), Bot.owner_id.in_(holding)))
        )
    )


def lifecycle_notice(event: str) -> None:
    """Tell active users when the server comes back after a gap or is about to stop."""
    from vektor.modules.admin.models import Heartbeat
    from vektor.modules.notify import service as notify
    from vektor.modules.notify import texts

    try:
        with new_session() as db:
            now = datetime.now(UTC)
            if event == "start":
                hb = db.get(Heartbeat, "worker")
                if hb is None or (now - hb.beat_at).total_seconds() < GAP_NOTICE_MINUTES * 60:
                    return
                for owner in _active_owners(db):
                    text = texts.back_online(
                        texts.locale(db, owner),
                        minutes=int((now - hb.beat_at).total_seconds() // 60),
                        start=hb.beat_at.strftime("%d.%m %H:%M"),
                        end=now.strftime("%d.%m %H:%M"),
                    )
                    notify.notify(db, owner, "status", text)
            else:
                for owner in _active_owners(db):
                    notify.send_now(db, owner, "status", texts.server_stop(texts.locale(db, owner)))
            db.commit()
    except Exception:  # noqa: BLE001 - a notice must never keep the worker from starting or stopping
        log.warning("lifecycle notice failed", exc_info=True)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs may contain tokens
    load_modules()
    signal.signal(signal.SIGTERM, _handle_stop)
    signal.signal(signal.SIGINT, _handle_stop)
    log.info("worker started, job kinds: %s", sorted(queue.HANDLERS) or "none")
    from vektor.modules.notify.profile import sync_on_start

    sync_on_start()
    lifecycle_notice("start")
    from vektor.modules.notify import live

    live.start_thread()  # keeps the /live messages fresh even while a long job runs
    last_housekeeping = 0.0
    last_market_sync = 0.0
    last_bot_tick = time.monotonic()
    last_poll = 0.0
    last_beat = 0.0
    last_sentiment = 0.0
    last_watch = time.monotonic()  # first check after the start has settled
    last_host = 0.0
    last_alerts = 0.0
    last_speed = 0.0
    last_ping = 0.0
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
        if now_utc.hour >= get_settings().daily_report_hour_utc and report_day != now_utc.date():
            report_day = now_utc.date()
            with new_session() as db:
                if report_due(db, now_utc):
                    queue.enqueue(db, "notify.daily_report", {}, max_attempts=1)
                    db.commit()
        if time.monotonic() - last_market_sync > get_settings().market_sync_minutes * 60:
            schedule_once("marketdata.sync")
            last_market_sync = time.monotonic()
        if time.monotonic() - last_alerts > 60:
            last_alerts = time.monotonic()
            try:
                schedule_once("watch.alerts")
            except Exception:  # noqa: BLE001 - the database may be restarting
                log.warning("alert check scheduling failed", exc_info=True)
        if time.monotonic() - last_bot_tick > BOT_TICK_SECONDS:
            last_bot_tick = time.monotonic()
            try:
                schedule_once("bot.tick")
            except Exception:  # noqa: BLE001 - the database may be restarting
                log.warning("bot tick scheduling failed", exc_info=True)
        if time.monotonic() - last_sentiment > 3600:
            last_sentiment = time.monotonic()
            with new_session() as db:
                queue.enqueue(db, "sentiment.fng", {}, max_attempts=2)
                db.commit()
            try:
                from vektor.modules.research.service import schedule_if_due

                with new_session() as db:
                    if schedule_if_due(db):
                        log.info("weekly research run queued")
                    db.commit()
                schedule_once("research.manage")  # hourly: forward results and demo trades move the stages
            except Exception:  # noqa: BLE001 - research must never stop the worker loop
                log.warning("research scheduling failed", exc_info=True)
        if time.monotonic() - last_host > 60:
            last_host = time.monotonic()
            try:
                from vektor.modules.admin import host

                speed = time.monotonic() - last_speed > host.SPEED_EVERY_SECONDS
                if speed:
                    last_speed = time.monotonic()
                with new_session() as db:
                    host.record(db, measure_speed=speed)
                    db.commit()
            except Exception:  # noqa: BLE001 - a measurement must never stop the worker loop
                log.warning("host measurement failed", exc_info=True)
        from vektor.modules.admin import watch

        if time.monotonic() - last_watch > watch.EVERY_SECONDS:
            last_watch = time.monotonic()
            try:
                with new_session() as db:
                    watch.run(db, get_settings().app_url.rstrip("/") + "/api/healthz")
                    db.commit()
            except Exception:  # noqa: BLE001 - watching must never stop the worker loop
                log.warning("public check failed", exc_info=True)
        if time.monotonic() - last_housekeeping > 600:
            with new_session() as db:
                queue.recover_stale(db)
                queue.purge_done(db)
                ratelimit.prune(db)
                from vektor.modules.identity.service import forget_old_ips, revoke_idle

                revoke_idle(db)
                forget_old_ips(db)
                db.commit()
            last_housekeeping = time.monotonic()
        if time.monotonic() - last_ping > PING_SECONDS:
            last_ping = time.monotonic()
            ping_outside()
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
    lifecycle_notice("stop")
    log.info("worker stopped")


if __name__ == "__main__":
    main()
