"""Accounts, sessions, consents and the user's rights over their data (GDPR export and erasure)."""

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from vektor.core import security
from vektor.core.config import get_settings
from vektor.core.db import utcnow
from vektor.core.errors import AppError, not_found
from vektor.modules.identity.models import CONSENTS, AuditEntry, AuthSession, User, UserConsent, UserProfile
from vektor.modules.identity.schemas import ProfileIn, RegisterIn

CONSENT_VERSION = "2026-11"
SEEN_EVERY = timedelta(minutes=5)
IDLE_LIMIT = timedelta(days=1)  # a session not used for a day is closed (the owner asked for short-lived sessions)


@dataclass
class Authenticated:
    user: User
    session: AuthSession


def audit(db: Session, user_id: uuid.UUID | None, action: str, ip: str | None = None, target: str | None = None):
    db.add(AuditEntry(user_id=user_id, action=action, target=target, ip_hash=security.hash_ip(ip) if ip else None))


def register(db: Session, data: RegisterIn) -> User:
    # who may register at all is decided by identity.invites.check before this is called
    if not (data.accept_terms and data.accept_privacy and data.confirm_age and data.accept_cookies):
        raise AppError("consent_required", 422)
    email = data.email.strip().lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise AppError("email_taken", 409)
    user = User(email=email, password_hash=security.hash_password(data.password))
    user.profile = UserProfile(display_name=data.display_name, interface_locale=data.interface_locale)
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppError("email_taken", 409) from exc
    now = utcnow()
    for kind in CONSENTS:
        db.add(UserConsent(user_id=user.id, kind=kind, version=CONSENT_VERSION, granted_at=now))
    return user


def authenticate(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))
    if not security.verify_password(user.password_hash if user else None, password):
        raise AppError("invalid_credentials", 401)
    if user.status != "active":
        raise AppError("account_disabled", 403)
    if security.needs_rehash(user.password_hash):
        user.password_hash = security.hash_password(password)
    user.last_login_at = utcnow()
    return user


def has_signed_in(db: Session, user_id: uuid.UUID) -> bool:
    return db.scalar(select(AuthSession.id).where(AuthSession.user_id == user_id).limit(1)) is not None


def open_session(
    db: Session, user: User, user_agent: str | None, ip: str | None = None, country: str | None = None
) -> str:
    token = security.new_token()
    now = utcnow()
    db.add(
        AuthSession(
            user_id=user.id,
            token_hash=security.hash_token(token),
            last_seen_at=now,
            expires_at=now + timedelta(days=get_settings().session_days),
            user_agent=(user_agent or "")[:300] or None,
            ip=(ip or "")[:45] or None,
            country=country,
        )
    )
    return token


def resolve(db: Session, token: str | None) -> Authenticated | None:
    if not token or len(token) > 100:
        return None
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == security.hash_token(token)))
    now = utcnow()
    if session is None or session.revoked_at is not None or session.expires_at <= now:
        return None
    if now - session.last_seen_at > IDLE_LIMIT:
        session.revoked_at = now
        return None
    user = db.get(User, session.user_id)
    if user is None or user.status != "active":
        return None
    if now - session.last_seen_at > SEEN_EVERY:
        session.last_seen_at = now
    return Authenticated(user=user, session=session)


def close_session(db: Session, session: AuthSession) -> None:
    session.revoked_at = utcnow()


def revoke_others(db: Session, user_id: uuid.UUID, keep: uuid.UUID | None) -> None:
    stmt = update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if keep is not None:
        stmt = stmt.where(AuthSession.id != keep)
    db.execute(stmt.values(revoked_at=utcnow()))


def list_sessions(db: Session, user_id: uuid.UUID) -> list[AuthSession]:
    return list(
        db.scalars(
            select(AuthSession)
            .where(
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > utcnow(),
                AuthSession.last_seen_at > utcnow() - IDLE_LIMIT,
            )
            .order_by(AuthSession.last_seen_at.desc())
        )
    )


IP_KEEP = timedelta(days=30)  # IP addresses are personal data: kept a month for security, then cleared


def forget_old_ips(db: Session) -> int:
    """Clear IP addresses older than IP_KEEP (sessions and sign-ups). Country and device stay."""
    cutoff = utcnow() - IP_KEEP
    n = db.execute(
        update(AuthSession).where(AuthSession.ip.is_not(None), AuthSession.created_at < cutoff).values(ip=None)
    ).rowcount
    n += db.execute(
        update(User).where(User.signup_ip.is_not(None), User.created_at < cutoff).values(signup_ip=None)
    ).rowcount
    return n or 0


def revoke_idle(db: Session) -> int:
    """Close every session that has not been used for IDLE_LIMIT. Returns how many."""
    res = db.execute(
        update(AuthSession)
        .where(AuthSession.revoked_at.is_(None), AuthSession.last_seen_at <= utcnow() - IDLE_LIMIT)
        .values(revoked_at=utcnow())
    )
    return res.rowcount or 0


def revoke_session(db: Session, user_id: uuid.UUID, session_id: uuid.UUID) -> None:
    session = db.get(AuthSession, session_id)
    if session is None or session.user_id != user_id:
        raise not_found()
    session.revoked_at = utcnow()


def update_profile(db: Session, user: User, data: ProfileIn) -> UserProfile:
    profile = user.profile
    for field, value in data.model_dump(exclude_unset=True).items():
        if field == "display_name" and value is not None:
            value = value.strip()
            if not value:
                raise AppError("invalid_input", 422)
        if field in ("display_name", "interface_locale") and value is None:
            continue
        setattr(profile, field, value)
    return profile


def change_password(db: Session, auth: Authenticated, current: str, new: str) -> None:
    if not security.verify_password(auth.user.password_hash, current):
        raise AppError("invalid_credentials", 401)
    auth.user.password_hash = security.hash_password(new)
    revoke_others(db, auth.user.id, keep=auth.session.id)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def export(db: Session, user: User) -> dict:
    """Everything stored about the user, in a portable form. New modules add their sections here."""
    from vektor.ai.models import AiUsageLog

    p = user.profile
    return {
        "format": "vektor-export-1",
        "exported_at": utcnow().isoformat(),
        "account": {
            "id": str(user.id),
            "email": user.email,
            "created_at": _iso(user.created_at),
            "last_login_at": _iso(user.last_login_at),
        },
        "profile": {
            "display_name": p.display_name,
            "interface_locale": p.interface_locale,
            "learning_locale": p.learning_locale,
            "education_level": p.education_level,
            "goal_text": p.goal_text,
        },
        "consents": [
            {
                "kind": c.kind,
                "version": c.version,
                "granted_at": _iso(c.granted_at),
                "revoked_at": _iso(c.revoked_at),
            }
            for c in db.scalars(select(UserConsent).where(UserConsent.user_id == user.id))
        ],
        "sessions": [
            {
                "created_at": _iso(s.created_at),
                "last_seen_at": _iso(s.last_seen_at),
                "user_agent": s.user_agent,
            }
            for s in db.scalars(select(AuthSession).where(AuthSession.user_id == user.id))
        ],
        "ai_usage": [
            {
                "created_at": _iso(u.created_at),
                "task": u.task,
                "provider": u.provider,
                "model": u.model,
                "input_tokens": u.input_tokens,
                "output_tokens": u.output_tokens,
            }
            for u in db.scalars(select(AiUsageLog).where(AiUsageLog.owner_id == user.id))
        ],
    }


def delete_account(db: Session, user: User, password: str) -> None:
    if not security.verify_password(user.password_hash, password):
        raise AppError("invalid_credentials", 401)
    db.execute(delete(User).where(User.id == user.id))
