from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from tests.conftest import register
from vektor.core.db import new_session
from vektor.modules.admin import watch
from vektor.modules.notify.models import Notification

T0 = datetime(2026, 12, 2, 3, 0, tzinfo=UTC)


def test_down_is_reported_once_after_three_failures_and_the_recovery_with_its_length(client):
    register(client, interface_locale="ru")
    with new_session() as db:
        steps = [
            watch.check(db, ok, T0 + timedelta(minutes=5 * i))
            for i, ok in enumerate([True, False, False, False, False, False, True, True])
        ]
        db.commit()
        assert steps == [None, None, None, "down", None, None, "up", None]
        notes = [n.text for n in db.scalars(select(Notification).order_by(Notification.created_at))]
    assert len(notes) == 2
    assert "недоступен" in notes[0] and "03:05" in notes[0]  # the break started with the first failed check
    assert "25 мин" in notes[1] and "03:05" in notes[1] and "03:30" in notes[1]


def test_a_single_failure_is_not_reported(client):
    register(client)
    with new_session() as db:
        assert [watch.check(db, ok, T0 + timedelta(minutes=5 * i)) for i, ok in enumerate([False, False, True])] == [
            None,
            None,
            None,
        ]


def test_probe_is_used(client):
    register(client)
    with new_session() as db:
        assert watch.run(db, "https://example.invalid/api/healthz", probe=lambda url: True) is None
