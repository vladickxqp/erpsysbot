from fastapi.testclient import TestClient
from sqlalchemy import select, text

from tests.conftest import ORIGIN, register
from vektor.core.db import get_engine
from vektor.core.security import SESSION_COOKIE
from vektor.modules.identity.models import AuthSession, User, UserConsent


def test_register_login_me_logout(client):
    r = register(client)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["email"] == "eva@example.org"
    assert body["profile"] == {
        "display_name": "Eva",
        "interface_locale": "de",
        "learning_locale": None,
        "education_level": None,
        "goal_text": None,
    }
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Secure" not in cookie

    assert client.get("/api/me").json()["email"] == "eva@example.org"
    assert client.post("/api/auth/logout").status_code == 204
    client.cookies.clear()
    assert client.get("/api/me").status_code == 401

    r = client.post("/api/auth/login", json={"email": "EVA@example.org", "password": "correct horse battery"})
    assert r.status_code == 200
    assert client.get("/api/me").status_code == 200


def test_register_rules(client, db):
    assert register(client, accept_cookies=False).json()["error"]["code"] == "consent_required"
    assert register(client, confirm_age=False).json()["error"]["code"] == "consent_required"
    r = register(client, password="short")
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_input"
    assert register(client).status_code == 201
    client.cookies.clear()
    assert register(client, email="Eva@Example.org").json()["error"]["code"] == "email_taken"
    kinds = sorted(c.kind for c in db.scalars(select(UserConsent)))
    assert kinds == ["age", "cookies", "privacy", "terms"]
    stored = db.scalar(select(User)).password_hash
    assert stored.startswith("$argon2id$") and "correct horse" not in stored


def test_wrong_password_and_unknown_email_look_the_same(client):
    register(client)
    client.cookies.clear()
    a = client.post("/api/auth/login", json={"email": "eva@example.org", "password": "wrong password!"})
    b = client.post("/api/auth/login", json={"email": "nobody@example.org", "password": "wrong password!"})
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["code"] == b.json()["error"]["code"] == "invalid_credentials"


def test_login_is_rate_limited(client):
    register(client)
    client.cookies.clear()
    codes = [
        client.post("/api/auth/login", json={"email": "eva@example.org", "password": "nope nope nope"}).status_code
        for _ in range(11)
    ]
    assert codes[:10] == [401] * 10 and codes[10] == 429


def test_changes_need_our_origin(client):
    register(client)
    r = client.patch("/api/me/profile", json={"goal_text": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "bad_origin"
    no_origin = TestClient(client.app, base_url="http://vektor.test")
    no_origin.cookies = client.cookies
    assert no_origin.post("/api/auth/logout").status_code == 403


def test_profile_update(client):
    register(client)
    r = client.patch("/api/me/profile", json={"interface_locale": "ru", "goal_text": "Physik verstehen"})
    assert r.status_code == 200
    assert r.json()["interface_locale"] == "ru" and r.json()["goal_text"] == "Physik verstehen"
    assert client.patch("/api/me/profile", json={"interface_locale": "fr"}).status_code == 422
    assert client.patch("/api/me/profile", json={"display_name": "   "}).status_code == 422


def test_password_change_signs_out_other_devices(client):
    register(client)
    other = TestClient(client.app, base_url="http://vektor.test")
    other.headers.update(ORIGIN)
    assert (
        other.post(
            "/api/auth/login", json={"email": "eva@example.org", "password": "correct horse battery"}
        ).status_code
        == 200
    )
    assert len(client.get("/api/me/sessions").json()) == 2

    r = client.post("/api/me/password", json={"current_password": "wrong", "new_password": "a new long password"})
    assert r.status_code == 401
    r = client.post(
        "/api/me/password",
        json={"current_password": "correct horse battery", "new_password": "a new long password"},
    )
    assert r.status_code == 204
    assert client.get("/api/me").status_code == 200
    assert other.get("/api/me").status_code == 401
    sessions = client.get("/api/me/sessions").json()
    assert len(sessions) == 1 and sessions[0]["current"] is True


def test_revoking_a_session_of_someone_else_is_not_found(client, db):
    register(client)
    mine = client.get("/api/me/sessions").json()[0]["id"]
    stranger = TestClient(client.app, base_url="http://vektor.test")
    stranger.headers.update(ORIGIN)
    register(stranger, email="mallory@example.org")
    assert stranger.delete(f"/api/me/sessions/{mine}").status_code == 404
    assert client.get("/api/me").status_code == 200


def test_session_expiry_and_tampered_cookie(client, db):
    register(client)
    client.cookies.clear()
    client.cookies.set(SESSION_COOKIE, "forged-token", domain="vektor.test")
    assert client.get("/api/me").status_code == 401
    client.cookies.clear()
    client.post("/api/auth/login", json={"email": "eva@example.org", "password": "correct horse battery"})
    with get_engine().begin() as conn:
        conn.execute(text("UPDATE sessions SET expires_at = now() - interval '1 minute'"))
    assert client.get("/api/me").status_code == 401


def test_export_and_delete_account(client, db):
    register(client)
    export = client.get("/api/me/export")
    assert export.status_code == 200
    assert "attachment" in export.headers["content-disposition"]
    data = export.json()
    assert data["format"] == "vektor-export-1"
    assert data["account"]["email"] == "eva@example.org"
    assert {c["kind"] for c in data["consents"]} == {"terms", "privacy", "age", "cookies"}
    assert "password_hash" not in str(data)

    assert client.post("/api/me/delete", json={"password": "wrong"}).status_code == 401
    assert client.post("/api/me/delete", json={"password": "correct horse battery"}).status_code == 204
    assert db.scalar(select(User)) is None
    assert db.scalar(select(AuthSession)) is None
    assert client.get("/api/me").status_code == 401


def test_legal_text_not_configured(client, tmp_path, monkeypatch):
    from vektor.core.config import get_settings

    monkeypatch.setattr(get_settings(), "legal_dir", str(tmp_path))
    r = client.get("/api/legal/privacy?locale=de")
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_configured"
    (tmp_path / "privacy.de.md").write_text("# Datenschutz", encoding="utf-8")
    assert client.get("/api/legal/privacy?locale=de").json()["markdown"] == "# Datenschutz"
    assert client.get("/api/legal/privacy?locale=ru").json()["locale"] == "de"
    assert client.get("/api/legal/secret?locale=de").status_code == 404


def test_health(client):
    assert client.get("/api/healthz").json() == {"ok": True}
