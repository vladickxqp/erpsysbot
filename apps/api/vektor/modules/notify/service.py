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
from decimal import Decimal

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.core.errors import AppError
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.notify import texts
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


def send_now(db: Session, owner_id: uuid.UUID, kind: str, text: str) -> Notification:
    """Store and send at once, without the queue: for a worker that is about to stop."""
    n = Notification(owner_id=owner_id, kind=kind, text=text[:3500])
    db.add(n)
    db.flush()
    if configured():
        try:
            send_job(db, Job(kind="notify.telegram", payload={"id": str(n.id)}))
        except Exception:  # noqa: BLE001 - the stop must not hang on Telegram
            log.warning("telegram send on stop failed")
    return n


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


def _guess_locale(msg: dict) -> str:
    code = ((msg.get("from") or {}).get("language_code") or "").lower()
    return code[:2] if code[:2] in texts.T else "en"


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
            _reply(chat_id, texts.T[_guess_locale(msg)]["invalid"])
            return
        existing = db.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id))
        if existing and existing.owner_id != row.owner_id:
            db.delete(existing)
            db.flush()
        link = db.get(TelegramLink, row.owner_id) or TelegramLink(owner_id=row.owner_id, chat_id=chat_id)
        link.chat_id, link.username = chat_id, (msg.get("from") or {}).get("username")
        db.add(link)
        db.delete(row)
        t = texts.T[texts.locale(db, row.owner_id)]
        _reply(chat_id, t["linked"].format(help=t["help"]))
        return
    link = db.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id))
    if link is None:
        _reply(chat_id, texts.T[_guess_locale(msg)]["notLinked"])
        return
    _reply(chat_id, command_reply(db, link.owner_id, command))


def command_reply(db: Session, owner_id: uuid.UUID, command: str) -> str:
    """Telegram commands only look or reduce risk; none of them can open a trade or switch to live."""
    from vektor.modules.bot import service as bot_service
    from vektor.modules.bot.models import Position
    from vektor.modules.signals.models import TradingSignal

    loc = texts.locale(db, owner_id)
    t = texts.T[loc]
    bot, _account = bot_service.get_or_create(db, owner_id)
    if command == "/status":
        last = bot.last_tick_at.strftime("%d.%m %H:%M UTC") if bot.last_tick_at else t["never"]
        names = ", ".join(texts.STRATEGY_NAMES.get(s, s) for s in bot.strategies)
        return t["statusLine"].format(
            state=t["state"].get(bot.status, bot.status),
            mode=t["mode"].get(bot.mode, bot.mode),
            strategies=names,
            symbols=", ".join(bot.symbols),
            last=last,
        )
    if command == "/balance":
        s = bot_service.stats(db, owner_id)
        return t["balance"].format(
            equity=texts.p(s["equity"]),
            cur=s["currency"],
            today=texts.signed(s["pnl_today"]),
            total=texts.signed(s["return_pct"]),
            dd=texts.p(s["drawdown_pct"]),
            trades=s["trades"],
        )
    if command == "/position":
        rows = bot_service.open_positions(db, owner_id)
        if not rows:
            return t["noPositions"]
        out = []
        for pos in rows:
            try:
                now = Decimal(str(bot_service.live_quote(pos.symbol)["last"]))
            except Exception:  # noqa: BLE001 - shown without a live price
                now = pos.entry_price
            pnl = (now - pos.entry_price) * pos.qty - pos.entry_fee
            out.append(
                t["positionLine"].format(
                    symbol=pos.symbol,
                    qty=texts.price(pos.qty),
                    entry=texts.price(pos.entry_price),
                    price=texts.price(now),
                    pnl=texts.signed(pnl),
                    cur="USDT",
                    stop=texts.price(pos.stop),
                    take=texts.price(pos.take),
                )
            )
        return "\n\n".join(out)
    if command == "/today":
        since = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        closed = list(
            db.scalars(
                select(Position).where(
                    Position.owner_id == owner_id, Position.status == "closed", Position.closed_at >= since
                )
            )
        )
        s = bot_service.stats(db, owner_id)
        pnl = sum((pos.pnl or Decimal(0) for pos in closed), Decimal(0))
        return t["today"].format(
            pnl=texts.signed(pnl),
            cur=s["currency"],
            n=len(closed),
            wins=sum(1 for pos in closed if (pos.pnl or 0) > 0),
            equity=texts.p(s["equity"]),
        )
    if command == "/signals":
        rows = list(db.scalars(select(TradingSignal).order_by(TradingSignal.candle_time.desc()).limit(5)))
        if not rows:
            return t["noSignals"]
        return "\n".join(
            t["signalLine"].format(
                time=r.candle_time.strftime("%d.%m %H:%M"),
                symbol=r.symbol,
                strategy=texts.STRATEGY_NAMES.get(r.strategy_id, r.strategy_id),
                status=t["signalStatus"].get(r.status, r.status),
            )
            for r in rows
        )
    if command == "/pause":
        bot_service.set_status(db, bot, "pause")
        return t["paused"]
    if command == "/stop":
        bot_service.set_status(db, bot, "emergency_stop")
        return t["stopped"]
    return t["help"]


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
