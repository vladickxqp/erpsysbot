"""Background jobs in PostgreSQL: enqueue in the request, run in the worker (FOR UPDATE SKIP LOCKED)."""

import logging
import uuid
from collections.abc import Callable
from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from vektor.core.db import new_session, utcnow
from vektor.core.errors import AppError
from vektor.jobs.models import Job

log = logging.getLogger("vektor.jobs")
Handler = Callable[[Session, Job], None]
HANDLERS: dict[str, Handler] = {}
STALE_AFTER = timedelta(minutes=30)
KEEP_DONE = timedelta(days=14)  # long enough for the uptime figure and the admin page


def handler(kind: str):
    def register(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn

    return register


class Permanent(Exception):
    """Raise from a handler when retrying cannot help."""


class Later(Exception):
    """Raise from a handler to run the job again after `seconds` without counting an attempt."""

    def __init__(self, seconds: int = 10):
        super().__init__(f"later in {seconds}s")
        self.seconds = seconds


def enqueue(db: Session, kind: str, payload: dict, owner_id: uuid.UUID | None = None, max_attempts: int = 3) -> Job:
    if kind not in HANDLERS:
        raise ValueError(f"no handler for job kind {kind!r}")
    job = Job(kind=kind, payload=payload, owner_id=owner_id, max_attempts=max_attempts)
    db.add(job)
    db.flush()
    return job


def get_for_owner(db: Session, job_id: uuid.UUID, owner_id: uuid.UUID) -> Job | None:
    job = db.get(Job, job_id)
    return job if job and job.owner_id == owner_id else None


def purge_done(db: Session, keep: timedelta = KEEP_DONE) -> int:
    """Finished jobs pile up by the thousand a day; only recent ones are of any use."""
    result = db.execute(delete(Job).where(Job.status == "done", Job.updated_at < utcnow() - keep))
    return result.rowcount or 0


def uptime(db: Session, days: int = 3) -> float | None:
    """Share of the last `days` in which the worker ran, measured by its bot ticks (every 2 minutes).

    Gaps longer than a few minutes are a sleeping or switched-off computer: the bot neither watched nor traded.
    """
    since = utcnow() - timedelta(days=days)
    times = list(
        db.scalars(
            select(Job.created_at).where(Job.kind == "bot.tick", Job.created_at >= since).order_by(Job.created_at)
        )
    )
    if not times:
        return None
    step = timedelta(minutes=5)  # one tick may be late; a longer silence counts as down time
    covered = sum((min(b - a, step) for a, b in zip(times, times[1:], strict=False)), timedelta(0))
    covered += min(utcnow() - times[-1], step)
    return min(100.0, covered / (utcnow() - since) * 100)


def recover_stale(db: Session) -> int:
    """Jobs left 'running' by a worker that died go back to the queue."""
    result = db.execute(
        update(Job)
        .where(Job.status == "running", Job.started_at < utcnow() - STALE_AFTER)
        .values(status="queued", run_after=utcnow())
    )
    return result.rowcount or 0


def run_one() -> bool:
    """Claim and run the next due job. Returns False when the queue is empty."""
    with new_session() as db:
        job = db.scalar(
            select(Job)
            .where(Job.status == "queued", Job.run_after <= utcnow())
            .order_by(Job.run_after)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return False
        job.status = "running"
        job.attempts += 1
        job.started_at = utcnow()
        db.commit()
        job_id = job.id

    with new_session() as db:
        job = db.get(Job, job_id)
        fn = HANDLERS.get(job.kind)
        try:
            if fn is None:
                raise Permanent(f"unknown job kind {job.kind}")
            fn(db, job)
            job.status = "done"
            job.error = None
            job.finished_at = utcnow()
            db.commit()
        except Later as exc:
            db.rollback()
            job = db.get(Job, job_id)
            job.status = "queued"
            job.attempts -= 1
            job.run_after = utcnow() + timedelta(seconds=exc.seconds)
            db.commit()
        except Exception as exc:  # noqa: BLE001 - every failure is recorded on the job
            db.rollback()
            job = db.get(Job, job_id)
            code = exc.code if isinstance(exc, AppError) else type(exc).__name__
            job.error = f"{code}: {exc}"[:2000]
            if isinstance(exc, Permanent) or job.attempts >= job.max_attempts:
                job.status = "failed"
                job.finished_at = utcnow()
            else:
                job.status = "queued"
                job.run_after = utcnow() + timedelta(seconds=30 * 4 ** (job.attempts - 1))
            db.commit()
            log.warning("job %s (%s) attempt %s failed: %s", job_id, job.kind, job.attempts, job.error)
    return True
