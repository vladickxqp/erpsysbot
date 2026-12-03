"""Telegram Mini App: the bot's "VEKTOR" button opens the web app inside Telegram and signs the user in.

Telegram hands the page signed launch data (initData). Its hash is checked with the bot token exactly as Telegram
documents it; only a Telegram account that was linked to a VEKTOR account (with a one-time code) can sign in.
"""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.core import ratelimit, security
from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.core.errors import AppError
from vektor.modules.identity import service as identity
from vektor.modules.identity.models import User
from vektor.modules.notify import service
from vektor.modules.notify.models import TelegramLink

MAX_AGE = 24 * 3600  # launch data older than a day is not accepted
router = APIRouter()


def verify(init_data: str, bot_token: str, now: float | None = None) -> dict:
    """The launch data's fields if the signature is right and fresh; raises otherwise."""
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received = pairs.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not received or not hmac.compare_digest(expected, received):
        raise AppError("telegram_login_invalid", 401)
    auth_date = int(pairs.get("auth_date") or 0)
    if (now or time.time()) - auth_date > MAX_AGE:
        raise AppError("telegram_login_expired", 401)
    return pairs


class LoginIn(BaseModel):
    init_data: str = Field(min_length=10, max_length=4096)


@router.post("/telegram/webapp-login")
def webapp_login(data: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    ip = security.client_ip(request)
    ratelimit.hit(db, f"tg-webapp:{security.hash_ip(ip)}", limit=30, window_seconds=900)
    db.commit()
    if not service.configured():
        raise AppError("telegram_not_configured", 503)
    fields = verify(data.init_data, service.token())
    tg_user = json.loads(fields.get("user") or "{}")
    # in a private chat with the bot the chat id is the user's id
    link = db.scalar(select(TelegramLink).where(TelegramLink.chat_id == int(tg_user.get("id") or 0)))
    if link is None:
        raise AppError("telegram_not_linked", 403)
    user = db.get(User, link.owner_id)
    if user is None or user.status != "active":
        raise AppError("account_disabled", 403)
    token = identity.open_session(db, user, request.headers.get("user-agent"), ip, security.client_country(request))
    identity.audit(db, user.id, "login_telegram", ip)
    settings = get_settings()
    # Telegram Desktop and Web show the app in a frame of telegram.org: the cookie must be allowed there too.
    # Requests that change something stay protected by the Origin check.
    response.set_cookie(
        security.SESSION_COOKIE,
        token,
        max_age=settings.session_days * 86400,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="none" if settings.secure_cookies else "lax",
        path="/",
    )
    return {"ok": True, "locale": user.profile.interface_locale if user.profile else "en"}
