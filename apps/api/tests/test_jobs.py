from datetime import timedelta

from sqlalchemy import update

from vektor.core.db import new_session, utcnow
from vektor.jobs import queue
from vektor.jobs.models import Job

runs: list[str] = []


@queue.handler("test.echo")
def echo(db, job):
    runs.append(job.payload["word"])


@queue.handler("test.flaky")
def flaky(db, job):
    raise RuntimeError("temporary")


@queue.handler("test.broken")
def broken(db, job):
    raise queue.Permanent("cannot work")


def add(kind, payload=None):
    with new_session() as db:
        job = queue.enqueue(db, kind, payload or {})
        db.commit()
        return job.id


def get(job_id):
    with new_session() as db:
        return db.get(Job, job_id)


def test_runs_job_once_and_marks_done():
    runs.clear()
    job_id = add("test.echo", {"word": "hello"})
    assert queue.run_one() is True
    assert queue.run_one() is False
    assert runs == ["hello"]
    job = get(job_id)
    assert job.status == "done" and job.attempts == 1 and job.finished_at is not None


def test_retries_with_backoff_then_fails():
    job_id = add("test.flaky")
    assert queue.run_one()
    job = get(job_id)
    assert job.status == "queued" and job.attempts == 1 and "temporary" in job.error
    assert job.run_after > utcnow()
    for _ in range(2):
        with new_session() as db:
            db.execute(update(Job).values(run_after=utcnow()))
            db.commit()
        queue.run_one()
    job = get(job_id)
    assert job.status == "failed" and job.attempts == 3


def test_permanent_error_fails_immediately():
    job_id = add("test.broken")
    queue.run_one()
    assert get(job_id).status == "failed"


def test_stale_running_job_is_recovered():
    job_id = add("test.echo", {"word": "again"})
    with new_session() as db:
        db.execute(update(Job).values(status="running", started_at=utcnow() - timedelta(hours=1)))
        assert queue.recover_stale(db) == 1
        db.commit()
    assert get(job_id).status == "queued"


def test_unknown_kind_cannot_be_enqueued():
    with new_session() as db:
        try:
            queue.enqueue(db, "nope", {})
        except ValueError:
            return
    raise AssertionError("expected ValueError")
