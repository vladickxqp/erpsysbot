"""Fixed-window rate limits stored in PostgreSQL (no Redis needed at this size)."""

from datetime import UTC, datetime

from sqlalchemy import DateTime, Integer, String, text
from sqlalchemy.orm import Mapped, Session, mapped_column

from vektor.core.db import Base
from vektor.core.errors import AppError


class RateLimit(Base):
    __tablename__ = "rate_limits"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, nullable=False)


def hit(db: Session, key: str, limit: int, window_seconds: int, now: datetime | None = None) -> None:
    """Count one attempt; raise `rate_limited` when the window is full."""
    now = now or datetime.now(UTC)
    start = datetime.fromtimestamp(now.timestamp() // window_seconds * window_seconds, UTC)
    count = db.execute(
        text(
            "INSERT INTO rate_limits (key, window_start, count) VALUES (:k, :w, 1) "
            "ON CONFLICT (key, window_start) DO UPDATE SET count = rate_limits.count + 1 RETURNING count"
        ),
        {"k": key, "w": start},
    ).scalar_one()
    if count > limit:
        retry = int(start.timestamp() + window_seconds - now.timestamp()) + 1
        raise AppError("rate_limited", 429, extra={"retry_after": retry})


def prune(db: Session, older_than_seconds: int = 86400) -> int:
    result = db.execute(
        text("DELETE FROM rate_limits WHERE window_start < now() - make_interval(secs => :s)"),
        {"s": older_than_seconds},
    )
    return result.rowcount or 0
