import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest

from tests.conftest import register
from vektor.core.config import get_settings
from vektor.core.db import new_session
from vektor.core.errors import AppError
from vektor.modules.notify import webapp
from vektor.modules.notify.models import TelegramLink

BOT = "123456:test-token-not-real"


def signed(fields: dict, token: str = BOT) -> str:
    check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    return urlencode({**fields, "hash": hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()})


def launch(user_id: int, age: int = 0) -> str:
    return signed({"auth_date": str(int(time.time()) - age), "query_id": "q1", "user": json.dumps({"id": user_id})})


def test_signature_is_checked_like_telegram_documents_it():
    assert json.loads(webapp.verify(launch(42), BOT)["user"])["id"] == 42
    with pytest.raises(AppError, match="telegram_login_invalid"):
        webapp.verify(launch(42).replace("q1", "q2"), BOT)  # changed after signing
    with pytest.raises(AppError, match="telegram_login_invalid"):
        webapp.verify(signed({"auth_date": str(int(time.time()))}, "other:token"), BOT)
    with pytest.raises(AppError, match="telegram_login_expired"):
        webapp.verify(launch(42, age=2 * 86400), BOT)


def test_only_a_linked_telegram_account_signs_in(client, monkeypatch):
    monkeypatch.setattr(get_settings(), "telegram_bot_token", BOT)
    me = register(client).json()
    client.post("/api/auth/logout")
    r = client.post("/api/telegram/webapp-login", json={"init_data": launch(777)})
    assert r.status_code == 403 and r.json()["error"]["code"] == "telegram_not_linked"
    with new_session() as db:
        db.add(TelegramLink(owner_id=__import__("uuid").UUID(me["id"]), chat_id=777, username="eva"))
        db.commit()
    r = client.post("/api/telegram/webapp-login", json={"init_data": launch(777)})
    assert r.status_code == 200 and r.json()["locale"] == "de"
    assert client.get("/api/me").json()["email"] == "eva@example.org"
    bad = client.post("/api/telegram/webapp-login", json={"init_data": launch(777) + "0"})
    assert bad.json()["error"]["code"] == "telegram_login_invalid"
