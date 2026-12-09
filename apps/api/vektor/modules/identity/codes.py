"""Six-digit codes by mail: the second step of every sign-in and the confirmation of a new account.

Active only when outgoing mail is configured (core.mailer). A code lives ten minutes, allows five tries and can be
sent again after a minute, five times at most. Only a keyed hash of it is stored.
"""

import hashlib
import hmac
import secrets
import uuid
from datetime import timedelta

from sqlalchemy import update
from sqlalchemy.orm import Session

from vektor.core import mailer
from vektor.core.config import get_settings
from vektor.core.db import utcnow
from vektor.core.errors import AppError
from vektor.modules.identity.models import EmailCode, User

TTL = timedelta(minutes=10)
MAX_ATTEMPTS = 5
RESEND_AFTER = timedelta(seconds=60)
MAX_SENDS = 5

TEXT = {
    "de": (
        "VEKTOR: dein Code {code}",
        "Dein Code für VEKTOR: {code}\n\nEr gilt 10 Minuten. "
        "Wenn du dich nicht angemeldet hast, ändere bitte dein Passwort.",
    ),
    "en": (
        "VEKTOR: your code {code}",
        "Your VEKTOR code: {code}\n\nIt is valid for 10 minutes. "
        "If you did not try to sign in, please change your password.",
    ),
    "ru": (
        "VEKTOR: ваш код {code}",
        "Ваш код для VEKTOR: {code}\n\nОн действует 10 минут. Если это были не вы, смените пароль.",
    ),
}


def enabled() -> bool:
    return mailer.configured()


def _hash(code_id: uuid.UUID, code: str) -> str:
    key = get_settings().secret_key.encode()
    return hmac.new(key, f"{code_id}:{code}".encode(), hashlib.sha256).hexdigest()


def _send(user: User, code: str) -> None:
    loc = user.profile.interface_locale if user.profile else "en"
    subject, body = TEXT.get(loc, TEXT["en"])
    try:
        mailer.send(user.email, subject.format(code=code), body.format(code=code))
    except mailer.MailError as exc:
        raise AppError("mail_failed", 503) from exc


def _new_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


def start(db: Session, user: User, purpose: str) -> EmailCode:
    """Send a fresh code; earlier unused codes of this user stop working."""
    now = utcnow()
    db.execute(update(EmailCode).where(EmailCode.user_id == user.id, EmailCode.used_at.is_(None)).values(used_at=now))
    row = EmailCode(
        user_id=user.id, purpose=purpose, code_hash="", expires_at=now + TTL, attempts=0, sends=1, sent_at=now
    )
    db.add(row)
    db.flush()
    code = _new_code()
    row.code_hash = _hash(row.id, code)
    _send(user, code)
    return row


def _open(db: Session, challenge: uuid.UUID) -> EmailCode:
    row = db.get(EmailCode, challenge)
    if row is None or row.used_at is not None:
        raise AppError("code_invalid", 400)
    return row


def resend(db: Session, challenge: uuid.UUID) -> None:
    row = _open(db, challenge)
    now = utcnow()
    if now - row.sent_at < RESEND_AFTER:
        raise AppError("code_wait", 429)
    if row.sends >= MAX_SENDS:
        raise AppError("code_too_many", 429)
    code = _new_code()
    row.code_hash, row.expires_at, row.attempts, row.sends, row.sent_at = (
        _hash(row.id, code),
        now + TTL,
        0,
        row.sends + 1,
        now,
    )
    _send(db.get(User, row.user_id), code)


def verify(db: Session, challenge: uuid.UUID, code: str) -> tuple[User, str]:
    """The user and the purpose if the code is right; wrong tries are counted and kept even though this raises."""
    row = _open(db, challenge)
    now = utcnow()
    if row.expires_at < now:
        raise AppError("code_expired", 400)
    if row.attempts >= MAX_ATTEMPTS:
        raise AppError("code_locked", 429)
    if not hmac.compare_digest(row.code_hash, _hash(row.id, code.strip())):
        row.attempts += 1
        db.commit()  # the request fails, but the try must count
        raise AppError("code_invalid", 400)
    row.used_at = now
    user = db.get(User, row.user_id)
    if user.status != "active":
        raise AppError("account_disabled", 403)
    if user.email_verified_at is None:
        user.email_verified_at = now
    return user, row.purpose
