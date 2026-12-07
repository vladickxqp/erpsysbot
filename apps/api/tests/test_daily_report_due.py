from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, update

from vektor.core.config import get_settings
from vektor.core.db import new_session
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.jobs.worker import report_due


def _clear():
    with new_session() as db:
        db.execute(delete(Job).where(Job.kind == "notify.daily_report"))
        db.commit()


def test_report_waits_for_the_hour_then_catches_up_after_sleep():
    _clear()
    hour = get_settings().daily_report_hour_utc
    today = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    with new_session() as db:
        assert report_due(db, today.replace(hour=hour - 1, minute=59)) is False
        # the laptop slept through the hour: two hours later the report is still owed
        assert report_due(db, today.replace(hour=min(hour + 2, 23), minute=5)) is True


def _sent_at(when):
    with new_session() as db:
        job = queue.enqueue(db, "notify.daily_report", {}, max_attempts=1)
        db.flush()
        db.execute(update(Job).where(Job.id == job.id).values(created_at=when))
        db.commit()


def test_report_goes_out_only_once_per_day():
    _clear()
    hour = get_settings().daily_report_hour_utc
    today = datetime.now(UTC).replace(minute=0, second=0, microsecond=0)
    later = today.replace(hour=min(hour + 1, 23), minute=30)
    _sent_at(today.replace(hour=hour) - timedelta(days=1))  # yesterday's report does not count
    with new_session() as db:
        assert report_due(db, later) is True
    _sent_at(today.replace(hour=hour, minute=10))
    with new_session() as db:
        assert report_due(db, later) is False
    _clear()
