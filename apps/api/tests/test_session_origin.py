from datetime import timedelta

from sqlalchemy import select

from tests.conftest import register
from vektor.core.db import new_session, utcnow
from vektor.modules.identity import service
from vektor.modules.identity.models import AuthSession, User


def test_ip_country_and_device_are_kept_for_the_session_and_the_sign_up(client):
    client.headers.update({"cf-connecting-ip": "203.0.113.7", "cf-ipcountry": "de", "user-agent": "Mozilla/5.0 Test"})
    register(client)
    with new_session() as db:
        s = db.scalars(select(AuthSession)).one()
        assert (s.ip, s.country, s.user_agent) == ("203.0.113.7", "DE", "Mozilla/5.0 Test")
        u = db.get(User, s.user_id)
        assert (u.signup_ip, u.signup_country, u.signup_user_agent) == ("203.0.113.7", "DE", "Mozilla/5.0 Test")


def test_unknown_country_is_left_empty(client):
    client.headers.update({"cf-ipcountry": "XX"})
    register(client)
    with new_session() as db:
        assert db.scalars(select(AuthSession)).one().country is None


def test_ip_addresses_are_cleared_after_30_days(client):
    client.headers.update({"cf-connecting-ip": "203.0.113.8", "cf-ipcountry": "AT"})
    register(client)
    with new_session() as db:
        assert service.forget_old_ips(db) == 0
        s = db.scalars(select(AuthSession)).one()
        u = db.get(User, s.user_id)
        s.created_at = u.created_at = utcnow() - timedelta(days=31)
        db.commit()
        assert service.forget_old_ips(db) == 2
        db.commit()
        db.refresh(s)
        db.refresh(u)
        assert s.ip is None and u.signup_ip is None
        assert s.country == "AT" and u.signup_country == "AT"  # the country stays
