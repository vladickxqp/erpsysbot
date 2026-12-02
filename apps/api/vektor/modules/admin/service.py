"""System health for the operator. The admin is the first registered, active account; nobody else sees this."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from vektor.core.config import get_settings
from vektor.core.db import get_db
from vektor.core.errors import AppError
from vektor.jobs.models import Job
from vektor.modules.admin.models import Heartbeat
from vektor.modules.identity.deps import current
from vektor.modules.identity.models import AuditEntry, User
from vektor.modules.identity.service import Authenticated

WORKER_STALE = timedelta(minutes=2)
# a series counts as fresh while its newest stored candle opened at most this long ago
FRESH = {
    "15m": timedelta(minutes=45),
    "1h": timedelta(hours=2, minutes=30),
    "4h": timedelta(hours=9),
    "1d": timedelta(days=2, hours=2),
}


def admin_id(db: Session) -> uuid.UUID | None:
    return db.scalar(select(User.id).where(User.status == "active").order_by(User.created_at, User.id).limit(1))


def is_admin(db: Session, user_id: uuid.UUID) -> bool:
    return admin_id(db) == user_id


def require_admin(auth: Authenticated = Depends(current), db: Session = Depends(get_db)) -> Authenticated:
    if not is_admin(db, auth.user.id):
        raise AppError("forbidden", 403)
    return auth


def beat(db: Session, name: str, info: dict | None = None) -> None:
    row = db.get(Heartbeat, name) or Heartbeat(name=name)
    row.beat_at, row.info = datetime.now(UTC), info or {}
    db.add(row)


def system(db: Session, now: datetime | None = None) -> dict:
    from vektor.modules.bot.models import Bot
    from vektor.modules.marketdata.models import MarketDataMeta
    from vektor.modules.notify import service as notify

    now = now or datetime.now(UTC)
    settings = get_settings()
    db.execute(text("select 1"))
    hb = db.get(Heartbeat, "worker")
    day = now - timedelta(hours=24)
    jobs: dict[str, dict[str, int]] = {}
    for kind, status, n in db.execute(
        select(Job.kind, Job.status, func.count()).where(Job.updated_at >= day).group_by(Job.kind, Job.status)
    ):
        jobs.setdefault(kind, {})[status] = n
    due = select(Job).where(Job.status == "queued", Job.run_after <= now).subquery()
    queued = db.scalar(select(func.count()).select_from(due)) or 0
    oldest = db.scalar(select(func.min(due.c.run_after)))
    failures = db.scalars(
        select(Job)
        .where(Job.status.notin_(("queued", "running", "done")), Job.updated_at >= day)
        .order_by(Job.updated_at.desc())
        .limit(20)
    )
    series = []
    for m in db.scalars(
        select(MarketDataMeta)
        .where(MarketDataMeta.exchange == settings.exchange)
        .order_by(MarketDataMeta.symbol, MarketDataMeta.timeframe)
    ):
        age = (now - m.last_candle_ts) if m.last_candle_ts else None
        limit = FRESH.get(m.timeframe)
        series.append(
            {
                "symbol": m.symbol,
                "timeframe": m.timeframe,
                "last_candle": m.last_candle_ts.isoformat() if m.last_candle_ts else None,
                "last_sync": m.last_sync_at.isoformat(),
                "error": m.last_error,
                "fresh": bool(age is not None and limit is not None and age <= limit),
            }
        )
    audit = db.execute(
        select(AuditEntry.action, AuditEntry.target, AuditEntry.created_at)
        .order_by(AuditEntry.created_at.desc())
        .limit(30)
    ).all()
    return {
        "now": now.isoformat(),
        "database": "ok",
        "worker": {
            "last_beat": hb.beat_at.isoformat() if hb else None,
            "alive": bool(hb and now - hb.beat_at <= WORKER_STALE),
            "info": hb.info if hb else {},
        },
        "queue": {"due": queued, "oldest_due": oldest.isoformat() if oldest else None, "last_24h": jobs},
        "failures": [
            {"kind": j.kind, "status": j.status, "error": (j.error or "")[:300], "at": j.updated_at.isoformat()}
            for j in failures
        ],
        "market_data": series,
        "users": db.scalar(select(func.count()).select_from(User)) or 0,
        "bots_running": db.scalar(select(func.count()).where(Bot.status == "RUNNING")) or 0,
        "telegram": notify.configured(),
        "exchange": settings.exchange,
        "audit": [{"action": a, "target": t, "at": c.isoformat()} for a, t, c in audit],
    }


router = APIRouter()


@router.get("/admin/live")
def live_view(_: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    """What the system is working on right now, for the live dashboard (polled every few seconds)."""
    from vektor.modules.notify import live

    return live.data(db)


@router.get("/admin/system")
def system_view(_: Authenticated = Depends(require_admin), db: Session = Depends(get_db)):
    return system(db)
