"""Registration by invitation: the admin creates a one-time link, valid for 7 days, that can be revoked.

Only the hash of the token is stored; the link itself is shown once, to the admin who created it.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.core import security
from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.core.errors import AppError, not_found
from vektor.modules.admin.service import require_admin
from vektor.modules.identity.models import Invite, User
from vektor.modules.identity.service import Authenticated, audit

VALID_FOR = timedelta(days=7)
router = APIRouter()


def mode() -> str:
    """open | invite | closed"""
    m = get_settings().registration
    return m if m in ("open", "invite", "closed") else "closed"


def find(db: Session, token: str | None, now: datetime | None = None) -> Invite | None:
    """The unused, unexpired, unrevoked invitation behind a token, or None."""
    if not token:
        return None
    now = now or datetime.now(UTC)
    inv = db.scalar(select(Invite).where(Invite.token_hash == security.hash_token(token)))
    if inv is None or inv.used_at or inv.revoked_at or inv.expires_at <= now:
        return None
    return inv


def check(db: Session, token: str | None) -> Invite | None:
    """Raise when this registration is not allowed; returns the invitation to mark as used."""
    m = mode()
    if m == "open":
        return None
    if db.scalar(select(User.id).limit(1)) is None:
        return None  # the very first account (the admin) needs no invitation
    if m == "closed":
        raise AppError("registration_closed", 403)
    inv = find(db, token)
    if inv is None:
        raise AppError("invite_required" if not token else "invite_invalid", 403)
    return inv


def _out(inv: Invite, now: datetime) -> dict:
    state = "used" if inv.used_at else "revoked" if inv.revoked_at else "expired" if inv.expires_at <= now else "open"
    return {
        "id": str(inv.id),
        "created_at": inv.created_at.isoformat(),
        "expires_at": inv.expires_at.isoformat(),
        "state": state,
        "used_at": inv.used_at.isoformat() if inv.used_at else None,
    }


@router.get("/auth/registration")
def registration(invite: str | None = None, db: Session = Depends(get_db)):
    """What the register page should show: the form, or why registration is not possible."""
    m = mode()
    first = db.scalar(select(User.id).limit(1)) is None
    return {"mode": m, "allowed": m == "open" or first or (m == "invite" and find(db, invite) is not None)}


@router.post("/admin/invites", status_code=201)
def create(auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    token = security.new_token()
    now = datetime.now(UTC)
    inv = Invite(token_hash=security.hash_token(token), created_by=auth.user.id, expires_at=now + VALID_FOR)
    db.add(inv)
    db.flush()
    audit(db, auth.user.id, "invite_created", target=str(inv.id))
    return {**_out(inv, now), "url": f"{get_settings().app_url.rstrip('/')}/register?invite={token}"}


@router.get("/admin/invites")
def list_invites(auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    now = datetime.now(UTC)
    rows = db.scalars(select(Invite).order_by(Invite.created_at.desc()).limit(30))
    return {"mode": mode(), "rows": [_out(i, now) for i in rows]}


@router.delete("/admin/invites/{invite_id}", status_code=204)
def revoke(invite_id: uuid.UUID, auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    inv = db.get(Invite, invite_id)
    if inv is None:
        raise not_found()
    if inv.used_at is None and inv.revoked_at is None:
        inv.revoked_at = datetime.now(UTC)
        audit(db, auth.user.id, "invite_revoked", target=str(inv.id))
