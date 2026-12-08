from datetime import timedelta

from sqlalchemy import delete, select

from vektor.core.db import new_session, utcnow
from vektor.jobs import queue
from vektor.jobs.models import Job


def _ticks(minutes_ago: list[int], kind: str = "bot.tick", status: str = "done"):
    with new_session() as db:
        db.execute(delete(Job).where(Job.kind == kind))
        for m in minutes_ago:
            at = utcnow() - timedelta(minutes=m)
            db.add(Job(kind=kind, payload={}, status=status, max_attempts=1, created_at=at, updated_at=at))
        db.commit()


def test_uptime_counts_sleep_as_down_time():
    day = 24 * 60
    # awake for the last day only, ticking every 2 minutes; the two days before it the laptop slept
    _ticks(list(range(0, day, 2)))
    with new_session() as db:
        share = queue.uptime(db, days=3)
    assert share is not None
    assert 30 < share < 36


def test_uptime_unknown_without_ticks():
    _ticks([])
    with new_session() as db:
        assert queue.uptime(db, days=3) is None


def test_old_finished_jobs_are_removed_open_ones_kept():
    _ticks([20 * 24 * 60, 60], kind="test.purge")
    with new_session() as db:
        long_ago = utcnow() - timedelta(days=20)
        db.add(
            Job(
                kind="test.purge.open",
                payload={},
                status="failed",
                max_attempts=1,
                created_at=long_ago,
                updated_at=long_ago,
            )
        )
        db.commit()
        queue.purge_done(db)
        db.commit()
        left = list(db.scalars(select(Job.kind).where(Job.kind.in_(("test.purge", "test.purge.open")))))
    assert sorted(left) == ["test.purge", "test.purge.open"]
    with new_session() as db:
        db.execute(delete(Job).where(Job.kind.in_(("test.purge", "test.purge.open"))))
        db.commit()
