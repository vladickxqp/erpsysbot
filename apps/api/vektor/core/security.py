"""Password hashing, session tokens, client addresses and the same-origin check."""

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from vektor.core.config import get_settings

SESSION_COOKIE = "vektor_session"
_hasher = PasswordHasher()
# Compared against when the e-mail is unknown, so a login takes the same time either way.
_DUMMY_HASH = _hasher.hash("vektor-dummy-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(stored: str | None, password: str) -> bool:
    try:
        return _hasher.verify(stored or _DUMMY_HASH, password) and stored is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(stored: str) -> bool:
    return _hasher.check_needs_rehash(stored)


def new_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def client_ip(request: Request) -> str:
    """Cloudflare sets CF-Connecting-IP; the gateway appends to X-Forwarded-For."""
    ip = request.headers.get("cf-connecting-ip")
    if not ip:
        forwarded = request.headers.get("x-forwarded-for", "")
        ip = forwarded.split(",")[0].strip() if forwarded else ""
    return ip or (request.client.host if request.client else "unknown")


def client_country(request: Request) -> str | None:
    """Two-letter country from Cloudflare's CF-IPCountry header (XX = unknown, T1 = Tor)."""
    code = (request.headers.get("cf-ipcountry") or "").strip().upper()
    return code if len(code) == 2 and code.isalnum() and code != "XX" else None


def hash_ip(ip: str) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, ip.encode(), hashlib.sha256).hexdigest()[:32]


UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}


class OriginCheck(BaseHTTPMiddleware):
    """Changing requests must come from our own pages (CSRF protection on top of SameSite cookies)."""

    async def dispatch(self, request: Request, call_next):
        if request.method in UNSAFE and request.url.path.startswith("/api/"):
            origin = request.headers.get("origin")
            if origin not in get_settings().origins:
                return JSONResponse(
                    {"error": {"code": "bad_origin", "message": "cross-origin request refused"}},
                    status_code=403,
                )
        return await call_next(request)
