"""User administration for the admin: list accounts, block and unblock, set a new password, end sessions, delete.

The admin's own account is protected from blocking and deletion. Every action is written to the audit log.
"""

import contextlib
import uuid

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, field_validator
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from vektor.core import security
from vektor.core.db import get_db
from vektor.core.errors import AppError, not_found
from vektor.modules.admin.service import require_admin
from vektor.modules.bot.models import Bot, Position
from vektor.modules.identity.models import AuditEntry, AuthSession, User, UserProfile
from vektor.modules.identity.schemas import _password
from vektor.modules.identity.service import IDLE_LIMIT, Authenticated, audit, revoke_others

router = APIRouter()


def _target(db: Session, auth: Authenticated, user_id: uuid.UUID, allow_self: bool = False) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise not_found()
    if user.id == auth.user.id and not allow_self:
        raise AppError("not_on_yourself", 409)
    return user


def _session(s: AuthSession) -> dict:
    return {
        "ip": s.ip,
        "country": s.country,
        "user_agent": s.user_agent,
        "created_at": s.created_at.isoformat() if s.created_at else None,
        "last_seen_at": s.last_seen_at.isoformat(),
    }


def _row(db: Session, u: User) -> dict:
    profile = db.get(UserProfile, u.id)
    bot = db.scalar(select(Bot).where(Bot.owner_id == u.id))
    active = list(
        db.scalars(
            select(AuthSession)
            .where(
                AuthSession.user_id == u.id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > func.now(),
                AuthSession.last_seen_at > func.now() - IDLE_LIMIT,
            )
            .order_by(AuthSession.last_seen_at.desc())
        )
    )
    last = db.scalar(
        select(AuthSession).where(AuthSession.user_id == u.id).order_by(AuthSession.created_at.desc()).limit(1)
    )
    held = db.scalar(
        select(func.count()).select_from(Position).where(Position.owner_id == u.id, Position.status == "open")
    )
    return {
        "id": str(u.id),
        "email": u.email,
        "name": profile.display_name if profile else None,
        "status": u.status,
        "created_at": u.created_at.isoformat() if u.created_at else None,
        "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
        "sessions": len(active),
        "active_sessions": [_session(s) for s in active],
        "last_session": None if last is None else _session(last),
        "signup": {"ip": u.signup_ip, "country": u.signup_country, "user_agent": u.signup_user_agent},
        "bot": None if bot is None else {"mode": bot.mode, "status": bot.status, "market": bot.market},
        "open_positions": held or 0,
    }


@router.get("/admin/users")
def users(auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(User).order_by(User.created_at))
    return [{**_row(db, u), "you": u.id == auth.user.id} for u in rows]


@router.get("/admin/audit")
def audit_log(auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    """The latest 150 entries of the audit log with the account e-mails (who did it, and to whom)."""
    entries = list(db.scalars(select(AuditEntry).order_by(AuditEntry.created_at.desc()).limit(150)))
    ids = {e.user_id for e in entries if e.user_id}
    for e in entries:
        with contextlib.suppress(ValueError, TypeError):
            ids.add(uuid.UUID(e.target or ""))
    emails = dict(db.execute(select(User.id, User.email).where(User.id.in_(ids))).all()) if ids else {}

    def who(value) -> str | None:
        try:
            return emails.get(value if isinstance(value, uuid.UUID) else uuid.UUID(value or ""))
        except (ValueError, TypeError):
            return None

    return [
        {
            "at": e.created_at.isoformat(),
            "action": e.action,
            "user": who(e.user_id),
            "target": who(e.target) or e.target,
        }
        for e in entries
    ]


@router.post("/admin/users/{user_id}/block")
def block(user_id: uuid.UUID, auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    """Block: no sign-in, all sessions ended; the bot opens nothing new but still guards open positions."""
    user = _target(db, auth, user_id)
    user.status = "disabled"
    revoke_others(db, user.id, keep=None)
    bot = db.scalar(select(Bot).where(Bot.owner_id == user.id))
    if bot is not None and bot.status in ("RUNNING", "RISK_LOCKED", "STARTING"):
        bot.status, bot.status_reason = "PAUSED", "account blocked by admin"
    audit(db, auth.user.id, "admin_block_user", target=str(user.id))
    return _row(db, user)


@router.post("/admin/users/{user_id}/unblock")
def unblock(user_id: uuid.UUID, auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    user = _target(db, auth, user_id)
    user.status = "active"
    audit(db, auth.user.id, "admin_unblock_user", target=str(user.id))
    return _row(db, user)


class PasswordIn(BaseModel):
    password: str

    check = field_validator("password")(_password)


@router.post("/admin/users/{user_id}/password", status_code=204)
def set_password(
    user_id: uuid.UUID, data: PasswordIn, auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)
):
    """A new password chosen by the admin; every session of that account ends."""
    user = _target(db, auth, user_id)
    user.password_hash = security.hash_password(data.password)
    revoke_others(db, user.id, keep=None)
    audit(db, auth.user.id, "admin_set_password", target=str(user.id))
    return Response(status_code=204)


@router.post("/admin/users/{user_id}/logout", status_code=204)
def logout_everywhere(user_id: uuid.UUID, auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    user = _target(db, auth, user_id, allow_self=False)
    revoke_others(db, user.id, keep=None)
    audit(db, auth.user.id, "admin_logout_user", target=str(user.id))
    return Response(status_code=204)


@router.delete("/admin/users/{user_id}", status_code=204)
def remove(user_id: uuid.UUID, auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    """Delete the account and all its data. Refused while it has open positions (they would be left unguarded)."""
    user = _target(db, auth, user_id)
    held = db.scalar(
        select(func.count())
        .select_from(Position)
        .where(Position.owner_id == user.id, Position.status.in_(("open", "opening")))
    )
    if held:
        raise AppError("close_positions_first", 409)
    audit(db, auth.user.id, "admin_delete_user", target=str(user.id))
    db.execute(delete(User).where(User.id == user.id))
    return Response(status_code=204)
