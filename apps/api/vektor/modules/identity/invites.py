"""Registration by invitation: the admin creates a link for a chosen number of people; it can be revoked.

Only the hash of the token is stored; the link itself is shown once, to the admin who created it.
"""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from vektor.core import security
from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.core.errors import AppError, not_found
from vektor.modules.admin.service import require_admin
from vektor.modules.identity.models import Invite, User
from vektor.modules.identity.service import Authenticated, audit

VALID_FOR = timedelta(days=7)
VALID_FOR_GROUP = timedelta(days=30)  # a link for several people is passed around for longer
MAX_USES = 1000
router = APIRouter()


def mode() -> str:
    """open | invite | closed"""
    m = get_settings().registration
    return m if m in ("open", "invite", "closed") else "closed"


def find(db: Session, token: str | None, now: datetime | None = None) -> Invite | None:
    """The unexpired, unrevoked invitation with a free place behind a token, or None."""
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


def take(db: Session, inv: Invite, user_id: uuid.UUID) -> None:
    """Use up one place. The database counts, so people who register at the same moment cannot exceed the limit."""
    now = datetime.now(UTC)
    row = db.execute(
        update(Invite)
        .where(Invite.id == inv.id, Invite.uses < Invite.max_uses, Invite.revoked_at.is_(None))
        .values(uses=Invite.uses + 1)
        .returning(Invite.uses, Invite.max_uses)
        .execution_options(synchronize_session=False)
    ).first()
    if row is None:
        raise AppError("invite_invalid", 403)
    db.refresh(inv)
    if row.uses >= row.max_uses:
        inv.used_at = now
    inv.used_by = user_id


def _out(inv: Invite, now: datetime) -> dict:
    state = "used" if inv.used_at else "revoked" if inv.revoked_at else "expired" if inv.expires_at <= now else "open"
    return {
        "id": str(inv.id),
        "created_at": inv.created_at.isoformat(),
        "expires_at": inv.expires_at.isoformat(),
        "state": state,
        "uses": inv.uses,
        "max_uses": inv.max_uses,
        "used_at": inv.used_at.isoformat() if inv.used_at else None,
    }


@router.get("/auth/registration")
def registration(invite: str | None = None, db: Session = Depends(get_db)):
    """What the register page should show: the form, or why registration is not possible."""
    m = mode()
    first = db.scalar(select(User.id).limit(1)) is None
    return {"mode": m, "allowed": m == "open" or first or (m == "invite" and find(db, invite) is not None)}


class InviteIn(BaseModel):
    max_uses: int = Field(default=1, ge=1, le=MAX_USES)


@router.post("/admin/invites", status_code=201)
def create(data: InviteIn | None = None, auth: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    places = data.max_uses if data else 1
    token = security.new_token()
    now = datetime.now(UTC)
    inv = Invite(
        token_hash=security.hash_token(token),
        created_by=auth.user.id,
        expires_at=now + (VALID_FOR if places == 1 else VALID_FOR_GROUP),
        max_uses=places,
        uses=0,
    )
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
