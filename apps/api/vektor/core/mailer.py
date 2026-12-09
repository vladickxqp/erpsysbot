"""Outgoing mail over SMTP with STARTTLS. Used only for short service messages (sign-in codes)."""

import smtplib
from email.message import EmailMessage

from vektor.core.config import get_settings


class MailError(Exception):
    pass


def configured() -> bool:
    s = get_settings()
    return bool(s.smtp_user and s.smtp_password)


def send(to: str, subject: str, body: str) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = s.smtp_from or s.smtp_user
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
            smtp.starttls()
            smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        raise MailError(type(exc).__name__) from exc
