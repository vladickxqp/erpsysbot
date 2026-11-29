"""Connecting a user's exchange API key: encrypted storage, permission check, balance.

Rules:
- Keys that may withdraw are refused. Only keys limited to reading and trading are stored.
- The key is checked against the exchange before it is stored; the secret is never returned or logged.
- Storing a key does not enable live trading. Live trading stays closed in this release.
"""

import json
import logging
import os
import uuid
from datetime import UTC, datetime

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from vektor.core import ratelimit
from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.core.errors import AppError
from vektor.modules.exchange.models import ExchangeCredential
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated, audit

log = logging.getLogger("vektor.exchange")


def _master() -> AESGCM:
    raw = get_settings().credentials_key.strip()
    try:
        key = bytes.fromhex(raw)
    except ValueError:
        key = b""
    if len(key) != 32:
        raise AppError("credentials_not_configured", 503)
    return AESGCM(key)


def _aad(owner_id: uuid.UUID, exchange: str) -> bytes:
    return f"vektor:{owner_id}:{exchange}".encode()


def seal(owner_id: uuid.UUID, exchange: str, api_key: str, secret: str) -> bytes:
    nonce = os.urandom(12)
    data = json.dumps({"key": api_key, "secret": secret}).encode()
    return nonce + _master().encrypt(nonce, data, _aad(owner_id, exchange))


def unseal(row: ExchangeCredential) -> tuple[str, str]:
    data = json.loads(_master().decrypt(row.sealed[:12], row.sealed[12:], _aad(row.owner_id, row.exchange)))
    return data["key"], data["secret"]


def private_client(exchange_id: str, api_key: str, secret: str):
    import ccxt

    cls = getattr(ccxt, exchange_id)
    return cls(
        {
            "apiKey": api_key,
            "secret": secret,
            "enableRateLimit": True,
            "timeout": 20_000,
            "options": {"defaultType": "spot"},
        }
    )


def inspect(ex) -> dict:
    """Ask Bybit what this key may do (v5 /user/query-api) and the spot balance. Raises on invalid keys."""
    info = ex.privateGetV5UserQueryApi()["result"]
    perms = info.get("permissions") or {}
    flat = sorted({p for values in perms.values() for p in (values or [])})
    bal = ex.fetch_balance()
    total = {k: v for k, v in (bal.get("total") or {}).items() if v}
    return {
        "permissions": {
            "list": flat,
            "withdraw": any("withdraw" in p.lower() for p in flat),
            "read_only": str(info.get("readOnly")) == "1",
            "ip_bound": bool(info.get("ips")) and info.get("ips") != ["*"],
            "expires_at": info.get("expiredAt") or None,
        },
        "balance": {k: str(v) for k, v in sorted(total.items())},
    }


def _error_code(exc: Exception) -> str:
    import ccxt

    if isinstance(exc, ccxt.AuthenticationError | ccxt.PermissionDenied):
        return "exchange_key_invalid"
    if isinstance(exc, ccxt.NetworkError):
        return "exchange_unreachable"
    return "exchange_check_failed"


def connect(db: Session, owner_id: uuid.UUID, api_key: str, secret: str, ip: str | None = None) -> ExchangeCredential:
    exchange = get_settings().exchange
    _master()  # fail before talking to the exchange if storage is not configured
    try:
        result = inspect(private_client(exchange, api_key, secret))
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001 - ccxt raises many types; the message may echo request data
        code = _error_code(exc)
        log.warning("exchange key check failed: %s (%s)", code, type(exc).__name__)
        raise AppError(code, 422) from None
    if result["permissions"]["withdraw"]:
        audit(db, owner_id, "exchange_key_refused", ip, target="withdraw")
        db.commit()
        raise AppError("withdraw_not_allowed", 422)
    row = db.get(ExchangeCredential, owner_id) or ExchangeCredential(owner_id=owner_id, exchange=exchange)
    row.exchange = exchange
    row.sealed = seal(owner_id, exchange, api_key, secret)
    row.key_hint = f"…{api_key[-4:]}"
    row.permissions, row.balance = result["permissions"], result["balance"]
    row.verified_at, row.last_error = datetime.now(UTC), None
    db.add(row)
    audit(db, owner_id, "exchange_key_connected", ip, target=exchange)
    return row


def refresh(db: Session, row: ExchangeCredential) -> ExchangeCredential:
    try:
        result = inspect(private_client(row.exchange, *unseal(row)))
    except AppError:
        raise
    except Exception as exc:  # noqa: BLE001
        row.last_error = _error_code(exc)
        return row
    row.permissions, row.balance = result["permissions"], result["balance"]
    row.verified_at, row.last_error = datetime.now(UTC), None
    return row


def view(row: ExchangeCredential | None) -> dict:
    configured = len(get_settings().credentials_key.strip()) == 64
    if row is None:
        return {"configured": configured, "connected": False}
    return {
        "configured": configured,
        "connected": True,
        "exchange": row.exchange,
        "key_hint": row.key_hint,
        "permissions": row.permissions,
        "balance": row.balance,
        "verified_at": row.verified_at.isoformat() if row.verified_at else None,
        "error": row.last_error,
        "live_trading": False,
    }


router = APIRouter()


class KeyIn(BaseModel):
    api_key: str = Field(min_length=10, max_length=100, pattern=r"^[A-Za-z0-9]+$")
    api_secret: str = Field(min_length=10, max_length=200, pattern=r"^[A-Za-z0-9]+$")


@router.get("/exchange/credentials")
def get_credentials(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    return view(db.get(ExchangeCredential, auth.user.id))


@router.put("/exchange/credentials")
def put_credentials(data: KeyIn, auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    ratelimit.hit(db, f"exchange-key:{auth.user.id}", limit=10, window_seconds=3600)
    db.commit()
    return view(connect(db, auth.user.id, data.api_key, data.api_secret))


@router.post("/exchange/credentials/refresh")
def refresh_credentials(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    row = db.get(ExchangeCredential, auth.user.id)
    if row is None:
        raise AppError("not_found", 404)
    ratelimit.hit(db, f"exchange-refresh:{auth.user.id}", limit=30, window_seconds=3600)
    return view(refresh(db, row))


@router.delete("/exchange/credentials", status_code=204)
def delete_credentials(auth: Authenticated = Depends(current), db: Session = Depends(get_db)):
    row = db.get(ExchangeCredential, auth.user.id)
    if row is not None:
        db.delete(row)
        audit(db, auth.user.id, "exchange_key_removed")
