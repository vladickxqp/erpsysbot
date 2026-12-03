"""/live in Telegram (admin only): one message that shows what the system is working on and refreshes itself.

The worker runs one job at a time, so a separate thread edits the live messages every few seconds; it only reads.
"""

import logging
import threading
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from vektor.jobs.models import Job

log = logging.getLogger("vektor.live")
EVERY_SECONDS = 10
LIVE_FOR = timedelta(minutes=10)
_active: dict[int, dict] = {}  # chat id -> {"message": id, "owner": uuid, "until": datetime}
_lock = threading.Lock()

TEXT = {
    "ru": {
        "title": "Что сейчас делает система",
        "research": "Пересчёт стратегий",
        "discovery": "Поиск настроек",
        "now": "сейчас",
        "left": "осталось ≈ {m} мин",
        "idle": "Сейчас ничего не считается.",
        "jobs": "Работает",
        "bot": "Бот",
        "tick": "последний такт {s} с назад",
        "positions": "позиций открыто: {n}",
        "paper": "Paper → Demo",
        "need": "{n}/{nmin} сигналов · {d}/{dmin} дн.",
        "next": "Следующий пересчёт",
        "updated": "обновлено {t} UTC · живое до {u}",
        "admin": "Эта функция только для администратора.",
        "kinds": {
            "marketdata.sync": "загрузка свечей",
            "marketdata.derivatives": "фандинг и открытый интерес",
            "signals.scan": "поиск сигналов",
            "bot.tick": "такт бота",
            "backtest.run": "бэктест",
            "research.manage": "автоматика стратегий",
            "notify.telegram": "отправка в Telegram",
            "notify.daily_report": "ежедневный отчёт",
            "sentiment.fng": "индекс страха и жадности",
        },
    },
    "de": {
        "title": "Woran das System gerade arbeitet",
        "research": "Bewertung der Strategien",
        "discovery": "Suche nach Einstellungen",
        "now": "jetzt",
        "left": "noch ≈ {m} min",
        "idle": "Gerade wird nichts berechnet.",
        "jobs": "Läuft",
        "bot": "Bot",
        "tick": "letzter Takt vor {s} s",
        "positions": "offene Positionen: {n}",
        "paper": "Paper → Demo",
        "need": "{n}/{nmin} Signale · {d}/{dmin} Tage",
        "next": "Nächste Bewertung",
        "updated": "aktualisiert {t} UTC · live bis {u}",
        "admin": "Diese Funktion ist nur für den Administrator.",
        "kinds": {
            "marketdata.sync": "Kerzen laden",
            "marketdata.derivatives": "Funding und Open Interest",
            "signals.scan": "Signalsuche",
            "bot.tick": "Bot-Takt",
            "backtest.run": "Backtest",
            "research.manage": "Strategiewahl",
            "notify.telegram": "Telegram senden",
            "notify.daily_report": "Tagesbericht",
            "sentiment.fng": "Fear & Greed",
        },
    },
    "en": {
        "title": "What the system is working on",
        "research": "Strategy evaluation",
        "discovery": "Settings search",
        "now": "now",
        "left": "≈ {m} min left",
        "idle": "Nothing is being computed right now.",
        "jobs": "Running",
        "bot": "Bot",
        "tick": "last tick {s} s ago",
        "positions": "open positions: {n}",
        "paper": "Paper → Demo",
        "need": "{n}/{nmin} signals · {d}/{dmin} days",
        "next": "Next evaluation",
        "updated": "updated {t} UTC · live until {u}",
        "admin": "This function is for the administrator only.",
        "kinds": {
            "marketdata.sync": "loading candles",
            "marketdata.derivatives": "funding and open interest",
            "signals.scan": "signal scan",
            "bot.tick": "bot tick",
            "backtest.run": "backtest",
            "research.manage": "strategy selection",
            "notify.telegram": "sending to Telegram",
            "notify.daily_report": "daily report",
            "sentiment.fng": "fear & greed",
        },
    },
}


def _chain(db: Session, kind: str, model, now: datetime) -> dict | None:
    """Progress of a job chain (one item per job): done, left, current item and the estimated time left."""
    job = db.scalar(select(Job).where(Job.kind == kind, Job.status.in_(("queued", "running"))).limit(1))
    if job is None:
        return None
    run_id = uuid.UUID(job.payload["run"])
    todo = job.payload.get("todo") or []
    done = db.scalar(select(func.count()).select_from(model).where(model.run_id == run_id)) or 0
    first, last = db.execute(
        select(func.min(model.created_at), func.max(model.created_at)).where(model.run_id == run_id)
    ).one()
    per_item = (last - first).total_seconds() / (done - 1) if done > 1 and first and last else None
    left_min = round(per_item * len(todo) / 60) if per_item else None
    current = todo[0] if todo else None
    return {"done": done, "total": done + len(todo), "current": current, "left_min": left_min}


def snapshot(db: Session, loc: str, until: datetime, now: datetime | None = None) -> str:
    from vektor.modules.bot.models import Bot, Position
    from vektor.modules.notify.texts import card, esc, head, strategy
    from vektor.modules.research import selector
    from vektor.modules.research.manage import forward_days, forward_r
    from vektor.modules.research.models import DiscoveryExperiment, StrategyEvaluation, StrategyStage
    from vektor.modules.research.service import RUN_EVERY

    now = now or datetime.now(UTC)
    t = TEXT[loc]
    out = [head("⚙️", t["title"])]
    busy = False
    for key, kind, model in (
        ("research", "research.evaluate", StrategyEvaluation),
        ("discovery", "research.discover", DiscoveryExperiment),
    ):
        p = _chain(db, kind, model, now)
        if p is None:
            continue
        busy = True
        rows = [(t[key], f"{p['done']}/{p['total']}")]
        if p["current"]:
            sym, sid = p["current"][0], p["current"][1]
            rows.append((t["now"], f"{strategy(sid, loc)} {sym.split('/')[0]}"))
        if p["left_min"] is not None:
            rows.append(("⏱", t["left"].format(m=p["left_min"])))
        out.append(card(rows))
    running = list(
        db.scalars(
            select(Job).where(Job.status == "running", Job.kind.not_in(("research.evaluate", "research.discover")))
        )
    )
    if running:
        busy = True
        rows = []
        for j in running:
            secs = int((now - j.started_at).total_seconds()) if j.started_at else 0
            rows.append((t["kinds"].get(j.kind, j.kind), f"{secs} s"))
        out.append(esc(t["jobs"]))
        out.append(card(rows))
    if not busy:
        out.append(esc(t["idle"]))
    bot = db.scalar(select(Bot))
    if bot is not None:
        ago = int((now - bot.last_tick_at).total_seconds()) if bot.last_tick_at else None
        held = db.scalar(select(func.count()).select_from(Position).where(Position.status == "open")) or 0
        out.append(
            card(
                [
                    (t["bot"], f"{bot.mode.upper()} · {bot.status}"),
                    ("", t["tick"].format(s=ago) if ago is not None else "—"),
                    ("", t["positions"].format(n=held)),
                ]
            )
        )
    paper = list(db.scalars(select(StrategyStage).where(StrategyStage.stage == "paper")))
    if paper:
        rows = []
        for s in paper:
            n = len(forward_r(db, s.strategy_id, s.symbol, s.since))
            d = int(forward_days(db, s.strategy_id, s.symbol, s.since))
            rows.append(
                (
                    f"{strategy(s.strategy_id, loc)} {s.symbol.split('/')[0]}",
                    t["need"].format(n=n, nmin=selector.FORWARD_MIN, d=d, dmin=selector.FORWARD_MIN_DAYS),
                )
            )
        out.append(esc(t["paper"]))
        out.append(card(rows))
    newest = db.scalar(select(func.max(StrategyEvaluation.created_at)))
    if newest is not None:
        out.append(card([(t["next"], (newest + RUN_EVERY).strftime("%d.%m %H:%M") + " UTC")]))
    out.append(f"<i>{esc(t['updated'].format(t=now.strftime('%H:%M:%S'), u=until.strftime('%H:%M')))}</i>")
    return "\n".join(out)


def start(db: Session, owner_id: uuid.UUID, chat_id: int, loc: str) -> None:
    """Send the live message and keep it fresh for LIVE_FOR (the admin only)."""
    from vektor.modules.admin.service import admin_id
    from vektor.modules.notify import service

    if admin_id(db) != owner_id:
        service.send_html(chat_id, TEXT[loc]["admin"])
        return
    until = datetime.now(UTC) + LIVE_FOR
    msg = service.call("sendMessage", chat_id=chat_id, text=snapshot(db, loc, until), parse_mode="HTML")
    with _lock:
        _active[chat_id] = {"message": msg["message_id"], "owner": owner_id, "until": until, "loc": loc}


def refresh_once() -> None:
    from vektor.core.db import new_session
    from vektor.modules.notify import service

    now = datetime.now(UTC)
    with _lock:
        items = list(_active.items())
    for chat_id, item in items:
        if now > item["until"]:
            with _lock:
                _active.pop(chat_id, None)
            continue
        try:
            with new_session() as db:
                text = snapshot(db, item["loc"], item["until"], now)
            service.call("editMessageText", chat_id=chat_id, message_id=item["message"], text=text, parse_mode="HTML")
        except Exception as exc:  # noqa: BLE001 - "message is not modified" and network errors: try again later
            if "not modified" not in str(exc):
                log.debug("live refresh failed: %s", exc)


def run_forever(stop: threading.Event) -> None:
    while not stop.wait(EVERY_SECONDS):
        refresh_once()


def start_thread() -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=run_forever, args=(stop,), name="telegram-live", daemon=True).start()
    return stop


def data(db: Session, now: datetime | None = None) -> dict:
    """Everything the work dashboard shows, as plain data."""
    from vektor.modules.bot.models import Bot, Position
    from vektor.modules.research import selector
    from vektor.modules.research.manage import demo_r, forward_days, forward_r
    from vektor.modules.research.models import DiscoveryExperiment, StrategyEvaluation, StrategyStage
    from vektor.modules.research.service import RUN_EVERY

    now = now or datetime.now(UTC)
    chains = {}
    for key, kind, model in (
        ("research", "research.evaluate", StrategyEvaluation),
        ("discovery", "research.discover", DiscoveryExperiment),
    ):
        chains[key] = _chain(db, kind, model, now)
    running = [
        {"kind": j.kind, "seconds": int((now - j.started_at).total_seconds()) if j.started_at else 0}
        for j in db.scalars(
            select(Job).where(Job.status == "running", Job.kind.not_in(("research.evaluate", "research.discover")))
        )
    ]
    queued = db.scalar(select(func.count()).select_from(Job).where(Job.status == "queued")) or 0
    from vektor.modules.admin.host import latest as host_latest
    from vektor.modules.admin.service import admin_id
    from vektor.modules.identity.models import UserProfile

    owner = admin_id(db)
    bots = sorted(db.scalars(select(Bot)), key=lambda b: (b.owner_id != owner, str(b.owner_id)))
    bot = bots[0] if bots else None

    def bot_row(b) -> dict:
        profile = db.get(UserProfile, b.owner_id)
        held = list(db.scalars(select(Position).where(Position.owner_id == b.owner_id, Position.status == "open")))
        return {
            "name": profile.display_name if profile else "—",
            "own": b.owner_id == owner,
            "mode": b.mode,
            "status": b.status,
            "market": b.market,
            "last_tick_at": b.last_tick_at.isoformat() if b.last_tick_at else None,
            "open_positions": len(held),
            "positions": [
                {
                    "symbol": p.symbol,
                    "side": p.side,
                    "market": p.market,
                    "leverage": p.leverage,
                    "strategy": p.strategy_id,
                    "entry": str(p.entry_price),
                }
                for p in held
            ],
        }

    stages = list(db.scalars(select(StrategyStage).where(StrategyStage.stage.in_(("paper", "demo")))))
    newest = db.scalar(select(func.max(StrategyEvaluation.created_at)))
    return {
        "now": now.isoformat(),
        "research": chains["research"],
        "discovery": chains["discovery"],
        "running": running,
        "queued": queued,
        "bot": None if bot is None else bot_row(bot),
        "bots": [bot_row(b) for b in bots],
        "host": host_latest(db),
        "stages": [
            {
                "strategy": s.strategy_id,
                "symbol": s.symbol,
                "stage": s.stage,
                "signals": len(forward_r(db, s.strategy_id, s.symbol, s.since)) if s.stage == "paper" else None,
                "days": round(forward_days(db, s.strategy_id, s.symbol, s.since), 1) if s.stage == "paper" else None,
                "since": s.since.isoformat(),
                "live": selector.live_ready(demo_r(db, s.strategy_id, s.symbol, s.since))
                if s.stage == "demo"
                else None,
            }
            for s in stages
        ],
        "need": {"signals": selector.FORWARD_MIN, "days": selector.FORWARD_MIN_DAYS},
        "live_need": {"trades": selector.LIVE_MIN_TRADES, "pf": selector.LIVE_MIN_PF},
        "next_run": (newest + RUN_EVERY).isoformat() if newest else None,
    }
