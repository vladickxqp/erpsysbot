"""Market sentiment from public sources. Each value carries its source; nothing here trades.

Crypto Fear & Greed Index: https://alternative.me/crypto/fear-and-greed-index/ (free API, attribution required).
News sentiment needs a licensed news API and is not part of this release.
"""

from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from vektor.core.db import get_db
from vektor.jobs import queue
from vektor.jobs.models import Job
from vektor.modules.identity.deps import current
from vektor.modules.identity.service import Authenticated
from vektor.modules.sentiment.models import FearGreed

FNG_URL = "https://api.alternative.me/fng/"
SOURCE = {
    "name": "alternative.me – Crypto Fear & Greed Index",
    "url": "https://alternative.me/crypto/fear-and-greed-index/",
}


def fetch_fng(limit: int = 60) -> list[dict]:
    r = httpx.get(FNG_URL, params={"limit": limit, "format": "json"}, timeout=15)
    r.raise_for_status()
    return r.json().get("data") or []


def store_fng(db: Session, rows: list[dict], now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    values = []
    for row in rows:
        try:
            day = datetime.fromtimestamp(int(row["timestamp"]), UTC).date()
            value = int(row["value"])
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= value <= 100:
            values.append(
                {"day": day, "value": value, "label": str(row.get("value_classification", ""))[:30], "fetched_at": now}
            )
    if not values:
        return 0
    stmt = insert(FearGreed).values(values)
    db.execute(
        stmt.on_conflict_do_update(
            index_elements=["day"],
            set_={"value": stmt.excluded.value, "label": stmt.excluded.label, "fetched_at": stmt.excluded.fetched_at},
        )
    )
    return len(values)


@queue.handler("sentiment.fng")
def fng_job(db: Session, job: Job) -> None:
    del job
    try:
        rows = fetch_fng()
    except httpx.HTTPError as exc:
        # the next hourly run tries again; the page shows the age of the last value
        raise RuntimeError(f"fear & greed unavailable: {type(exc).__name__}") from exc
    store_fng(db, rows)


def latest(db: Session, days: int = 30) -> dict:
    rows = list(db.scalars(select(FearGreed).order_by(FearGreed.day.desc()).limit(days)))
    return {
        "latest": {"day": rows[0].day.isoformat(), "value": rows[0].value, "label": rows[0].label} if rows else None,
        "history": [{"day": r.day.isoformat(), "value": r.value} for r in reversed(rows)],
        "fetched_at": rows[0].fetched_at.isoformat() if rows else None,
        "source": SOURCE,
    }


router = APIRouter()


@router.get("/market/sentiment")
def sentiment(_: Authenticated = Depends(current), db: Session = Depends(get_db)):
    return {"fear_greed": latest(db), "news": {"available": False}}
