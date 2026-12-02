"""Watch whether the site is reachable from the internet (through the tunnel), not only from inside.

The worker asks the public address every few minutes. After three failed checks in a row the admin is told once;
when it answers again, the admin gets the length of the break. When the whole internet connection is gone, the
first message may not get through, but the one about the recovery does.
"""

from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from vektor.modules.admin.models import Heartbeat
from vektor.modules.admin.service import admin_id

NAME = "public"
FAILS_BEFORE_ALERT = 3
EVERY_SECONDS = 300


def reachable(url: str) -> bool:
    import httpx

    try:
        return httpx.get(url, timeout=15, follow_redirects=False).status_code == 200
    except httpx.HTTPError:
        return False


def check(db: Session, ok: bool, now: datetime | None = None) -> str | None:
    """Record one check. Returns "down" or "up" when a message was sent, else None."""
    from vektor.modules.notify import texts
    from vektor.modules.notify.service import notify

    now = now or datetime.now(UTC)
    row = db.get(Heartbeat, NAME) or Heartbeat(name=NAME, beat_at=now, info={})
    db.add(row)
    info = dict(row.info or {})
    owner = admin_id(db)
    sent = None
    if ok:
        if info.get("alerted") and owner is not None:
            since = datetime.fromisoformat(info["down_since"])
            notify(
                db,
                owner,
                "status",
                texts.public_up(
                    texts.locale(db, owner),
                    minutes=int((now - since).total_seconds() // 60),
                    start=since.strftime("%d.%m %H:%M"),
                    end=now.strftime("%d.%m %H:%M"),
                ),
            )
            sent = "up"
        info = {"ok": True}
    else:
        fails = int(info.get("fails", 0)) + 1
        info = {**info, "ok": False, "fails": fails, "down_since": info.get("down_since") or now.isoformat()}
        if fails >= FAILS_BEFORE_ALERT and not info.get("alerted") and owner is not None:
            since = datetime.fromisoformat(info["down_since"])
            notify(db, owner, "status", texts.public_down(texts.locale(db, owner), start=since.strftime("%d.%m %H:%M")))
            info["alerted"] = True
            sent = "down"
    row.beat_at, row.info = now, info
    return sent


def run(db: Session, url: str, probe: Callable[[str], bool] = reachable) -> str | None:
    return check(db, probe(url))
