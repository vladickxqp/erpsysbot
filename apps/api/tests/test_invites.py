from datetime import UTC, datetime, timedelta

import pytest

from tests.conftest import register
from vektor.core.config import get_settings
from vektor.core.db import new_session
from vektor.modules.identity.models import Invite


@pytest.fixture
def invite_mode(monkeypatch):
    monkeypatch.setattr(get_settings(), "registration", "invite")


def token_of(url: str) -> str:
    return url.split("invite=")[1]


def test_first_account_needs_no_invitation_others_do(client, invite_mode):
    assert client.get("/api/auth/registration").json() == {"mode": "invite", "allowed": True}
    assert register(client).status_code == 201
    created = client.post("/api/admin/invites").json()
    assert created["url"].startswith(get_settings().app_url.rstrip("/") + "/register?invite=")
    client.post("/api/auth/logout")
    assert client.get("/api/auth/registration").json()["allowed"] is False
    r = register(client, email="max@example.org", name="Max")
    assert r.status_code == 403 and r.json()["error"]["code"] == "invite_required"
    r = register(client, email="max@example.org", name="Max", invite="wrong")
    assert r.json()["error"]["code"] == "invite_invalid"
    token = token_of(created["url"])
    assert client.get(f"/api/auth/registration?invite={token}").json()["allowed"] is True
    assert register(client, email="max@example.org", name="Max", invite=token).status_code == 201
    client.post("/api/auth/logout")
    r = register(client, email="ina@example.org", name="Ina", invite=token)  # one time only
    assert r.json()["error"]["code"] == "invite_invalid"


def test_revoked_and_expired_links_do_not_work_and_only_the_admin_manages_them(client, invite_mode):
    register(client)
    first = client.post("/api/admin/invites").json()
    second = client.post("/api/admin/invites").json()
    assert client.delete(f"/api/admin/invites/{first['id']}").status_code == 204
    with new_session() as db:
        inv = db.get(Invite, __import__("uuid").UUID(second["id"]))
        inv.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db.commit()
    states = {r["id"]: r["state"] for r in client.get("/api/admin/invites").json()["rows"]}
    assert states == {first["id"]: "revoked", second["id"]: "expired"}
    assert "url" not in client.get("/api/admin/invites").json()["rows"][0]  # the link is shown only once
    client.post("/api/auth/logout")
    for inv in (first, second):
        r = register(client, email="max@example.org", name="Max", invite=token_of(inv["url"]))
        assert r.json()["error"]["code"] == "invite_invalid"
    third = None
    with new_session() as db:
        third = db.query(Invite).count()
    assert third == 2
    assert client.post("/api/admin/invites").status_code == 401


def test_closed_mode_refuses_everyone_after_the_first(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "registration", "closed")
    assert register(client).status_code == 201
    client.post("/api/auth/logout")
    r = register(client, email="max@example.org", name="Max")
    assert r.json()["error"]["code"] == "registration_closed"


def test_a_link_for_several_people_works_exactly_that_often(client, invite_mode):
    register(client)
    made = client.post("/api/admin/invites", json={"max_uses": 2}).json()
    assert (made["uses"], made["max_uses"]) == (0, 2)
    for bad in (0, 1001):
        assert client.post("/api/admin/invites", json={"max_uses": bad}).status_code == 422
    client.post("/api/auth/logout")
    token = token_of(made["url"])
    for n in (1, 2):
        assert register(client, email=f"p{n}@example.org", name=f"P{n}", invite=token).status_code == 201
        client.post("/api/auth/logout")
    r = register(client, email="p3@example.org", name="P3", invite=token)
    assert r.json()["error"]["code"] == "invite_invalid"
    with new_session() as db:
        inv = db.query(Invite).one()
        assert inv.uses == 2 and inv.used_at is not None


def test_a_failed_registration_takes_no_place(client, invite_mode):
    register(client)
    token = token_of(client.post("/api/admin/invites", json={"max_uses": 5}).json()["url"])
    client.post("/api/auth/logout")
    r = register(client, email="p1@example.org", name="P1", invite=token, accept_cookies=False)
    assert r.status_code == 422 and r.json()["error"]["code"] == "consent_required"
    assert register(client, invite=token).json()["error"]["code"] == "email_taken"
    with new_session() as db:
        assert db.query(Invite).one().uses == 0
