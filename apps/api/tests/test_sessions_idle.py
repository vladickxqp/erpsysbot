from datetime import timedelta

from sqlalchemy import select

from tests.conftest import register
from vektor.core.db import new_session, utcnow
from vektor.modules.identity import service
from vektor.modules.identity.models import AuthSession


def test_a_session_unused_for_a_day_is_closed_and_not_listed(client):
    register(client)
    assert client.get("/api/me").status_code == 200
    with new_session() as db:
        s = db.scalars(select(AuthSession)).one()
        s.last_seen_at = utcnow() - timedelta(days=1, minutes=1)
        db.commit()
    # refused on its next use (the request is rolled back, so the housekeeping job marks it closed for good)
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/me").status_code == 401
    with new_session() as db:
        assert service.list_sessions(db, db.scalars(select(AuthSession)).one().user_id) == []


def test_housekeeping_closes_idle_sessions(client):
    register(client)
    with new_session() as db:
        s = db.scalars(select(AuthSession)).one()
        s.last_seen_at = utcnow() - timedelta(days=2)
        db.commit()
        assert service.revoke_idle(db) == 1
        db.commit()
        assert service.list_sessions(db, s.user_id) == []
