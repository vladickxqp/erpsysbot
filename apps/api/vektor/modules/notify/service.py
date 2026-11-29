"""Notifications (stored, shown in the app) and Telegram delivery plus a few safe commands.

Telegram commands can only look or reduce risk (status, balance, pause, stop). They never start live trading
and never bypass the Risk Manager. Without TELEGRAM_BOT_TOKEN everything except sending works and the app shows
"not configured".
"""

import hashlib
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.core.errors import AppError
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.notify.models import Notification, TelegramLink, TelegramLinkCode, TelegramState

log = logging.getLogger("vektor.telegram")
API = "https://api.telegram.org/bot{token}/{method}"
NOTIFY_KINDS = {"entry", "exit", "risk", "error", "status", "report", "signal"}
_client: httpx.Client | None = None


def token() -> str:
    return get_settings().telegram_bot_token.strip()


def configured() -> bool:
    return bool(token())


def http() -> httpx.Client:
    global _client
    if _client is None:
        _client = httpx.Client(timeout=15)
    return _client


def call(method: str, **params) -> dict:
    if not configured():
        raise AppError("telegram_not_configured", 503)
    r = http().post(API.format(token=token(), method=method), json=params)
    data = r.json()
    if not data.get("ok"):
        # the description never contains the token; the URL (which does) is not included
        raise RuntimeError(f"telegram {method}: {data.get('description', r.status_code)}")
    return data["result"]


def notify(db: Session, owner_id: uuid.UUID, kind: str, text: str) -> Notification:
    n = Notification(owner_id=owner_id, kind=kind, text=text[:3500])
    db.add(n)
    db.flush()
    if kind in NOTIFY_KINDS and configured():
        queue.enqueue(db, "notify.telegram", {"id": str(n.id)}, owner_id=owner_id, max_attempts=3)
    return n


@queue.handler("notify.telegram")
def send_job(db: Session, job: Job) -> None:
    n = db.get(Notification, uuid.UUID(job.payload["id"]))
    if n is None or n.telegram_sent_at:
        return
    link = db.get(TelegramLink, n.owner_id)
    if link is None:
        return
    try:
        call("sendMessage", chat_id=link.chat_id, text=f"VEKTOR · {n.text}", disable_web_page_preview=True)
        n.telegram_sent_at = datetime.now(UTC)
        n.telegram_error = None
    except Exception as exc:
        n.telegram_error = str(exc)[:200]
        db.commit()
        raise


def link_code(db: Session, owner_id: uuid.UUID) -> dict:
    if not configured():
        raise AppError("telegram_not_configured", 503)
    code = secrets.token_hex(4).upper()
    db.add(
        TelegramLinkCode(
            code_hash=hashlib.sha256(code.encode()).hexdigest(),
            owner_id=owner_id,
            expires_at=datetime.now(UTC) + timedelta(minutes=10),
        )
    )
    try:
        username = call("getMe").get("username")
    except Exception:  # noqa: BLE001 - the code still works; only the link to the bot is missing
        username = None
    return {"code": code, "bot_username": username, "expires_in_minutes": 10}


def status(db: Session, owner_id: uuid.UUID) -> dict:
    link = db.get(TelegramLink, owner_id)
    return {"configured": configured(), "linked": link is not None, "username": link.username if link else None}


def unlink(db: Session, owner_id: uuid.UUID) -> None:
    link = db.get(TelegramLink, owner_id)
    if link:
        db.delete(link)


def _reply(chat_id: int, text: str) -> None:
    try:
        call("sendMessage", chat_id=chat_id, text=text)
    except Exception:  # noqa: BLE001
        log.warning("telegram reply failed")


def handle_update(db: Session, update: dict) -> None:
    msg = update.get("message") or {}
    chat = msg.get("chat") or {}
    text = (msg.get("text") or "").strip()
    chat_id = chat.get("id")
    if not chat_id or not text or chat.get("type") != "private":
        return
    parts = text.split()
    command = parts[0].split("@")[0].lower()
    if command == "/start" and len(parts) == 2:
        row = db.get(TelegramLinkCode, hashlib.sha256(parts[1].upper().encode()).hexdigest())
        if row is None or row.expires_at < datetime.now(UTC):
            _reply(chat_id, "Code invalid or expired. Create a new one in VEKTOR → Settings.")
            return
        existing = db.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id))
        if existing and existing.owner_id != row.owner_id:
            db.delete(existing)
            db.flush()
        link = db.get(TelegramLink, row.owner_id) or TelegramLink(owner_id=row.owner_id, chat_id=chat_id)
        link.chat_id, link.username = chat_id, (msg.get("from") or {}).get("username")
        db.add(link)
        db.delete(row)
        _reply(chat_id, "Linked. You will receive VEKTOR notifications here. /status /balance /pause /stop")
        return
    link = db.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id))
    if link is None:
        _reply(chat_id, "This chat is not linked. Open VEKTOR → Settings → Telegram to get a code.")
        return
    from vektor.modules.bot import service as bot_service

    bot, _account = bot_service.get_or_create(db, link.owner_id)
    if command == "/status":
        _reply(chat_id, f"Bot: {bot.status} ({bot.mode}). Strategies: {', '.join(bot.strategies)}")
    elif command == "/balance":
        s = bot_service.stats(db, link.owner_id)
        _reply(
            chat_id,
            f"Equity {float(s['equity']):.2f} {s['currency']} · today {float(s['pnl_today']):+.2f} · "
            f"drawdown {s['drawdown_pct']:.2f} % · trades {s['trades']}",
        )
    elif command == "/pause":
        bot_service.set_status(db, bot, "pause")
        _reply(chat_id, "Bot paused.")
    elif command == "/stop":
        bot_service.set_status(db, bot, "emergency_stop")
        _reply(chat_id, "Emergency stop: positions closed, bot stopped.")
    else:
        _reply(chat_id, "Commands: /status /balance /pause /stop")


def poll_once(db: Session) -> int:
    """Fetch and handle pending updates without waiting (called from the worker loop)."""
    if not configured():
        return 0
    state = db.get(TelegramState, 1) or TelegramState(id=1, update_offset=0)
    db.add(state)
    try:
        updates = call("getUpdates", offset=state.update_offset, timeout=0, allowed_updates=["message"])
    except RuntimeError as exc:
        if "webhook" not in str(exc).lower():
            raise
        # a webhook left by an earlier program blocks polling; VEKTOR uses polling only
        call("deleteWebhook", drop_pending_updates=False)
        updates = call("getUpdates", offset=state.update_offset, timeout=0, allowed_updates=["message"])
    for u in updates:
        state.update_offset = u["update_id"] + 1
        try:
            handle_update(db, u)
        except Exception:  # noqa: BLE001 - a broken message must not block the queue
            log.exception("telegram update failed")
        db.commit()
    return len(updates)
