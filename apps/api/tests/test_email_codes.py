import re

import pytest

from tests.conftest import PASSWORD, register
from vektor.core import mailer
from vektor.core.config import get_settings


@pytest.fixture
def mail(monkeypatch):
    sent = []
    monkeypatch.setattr(get_settings(), "smtp_user", "bot@example.com")
    monkeypatch.setattr(get_settings(), "smtp_password", "app-password")
    monkeypatch.setattr(mailer, "send", lambda to, subject, body: sent.append((to, subject, body)))
    return sent


def _code(sent):
    return re.search(r"\b(\d{6})\b", sent[-1][2]).group(1)


def test_without_mail_sign_in_works_as_before(client):
    assert register(client).status_code == 201


def test_sign_up_needs_the_code_from_the_mail(client, mail):
    r = register(client)
    assert r.status_code == 202 and r.json()["code_required"]
    challenge = r.json()["challenge"]
    assert client.get("/api/me").status_code == 401  # no session before the code
    assert client.post("/api/auth/verify", json={"challenge": challenge, "code": "000000"}).status_code in (400, 422)
    ok = client.post("/api/auth/verify", json={"challenge": challenge, "code": _code(mail)})
    assert ok.status_code == 200, ok.text
    assert client.get("/api/me").status_code == 200
    # a code works once
    assert client.post("/api/auth/verify", json={"challenge": challenge, "code": _code(mail)}).status_code == 400


def test_sign_in_is_two_steps_and_wrong_codes_lock(client, mail):
    r = register(client)
    client.post("/api/auth/verify", json={"challenge": r.json()["challenge"], "code": _code(mail)})
    email = mail[-1][0]
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 202
    challenge, right = r.json()["challenge"], _code(mail)
    wrong = "111111" if right != "111111" else "222222"
    for _ in range(5):
        assert client.post("/api/auth/verify", json={"challenge": challenge, "code": wrong}).status_code == 400
    assert client.post("/api/auth/verify", json={"challenge": challenge, "code": right}).status_code == 429


def test_failed_mail_creates_no_account(client, monkeypatch, mail):
    def down(*a, **k):
        raise mailer.MailError("SMTPAuthenticationError")

    monkeypatch.setattr(mailer, "send", down)
    assert register(client).status_code == 503
    monkeypatch.setattr(mailer, "send", lambda *a: mail.append(a))
    assert register(client).status_code == 202  # same address can sign up again: nothing was kept
