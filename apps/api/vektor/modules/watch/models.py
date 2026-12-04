import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Numeric, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from vektor.core.db import Base, CreatedMixin, IdMixin, utcnow


class FavoriteCoin(Base):
    """A coin the user marked with a star: shown first on the market page and in the quick search."""

    __tablename__ = "favorite_coins"
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    symbol: Mapped[str] = mapped_column(String(30), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class PriceAlert(IdMixin, CreatedMixin, Base):
    """Tell the user on Telegram once the price crosses a level. Fires once, then stays as history."""

    __tablename__ = "price_alerts"
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    symbol: Mapped[str] = mapped_column(String(30), nullable=False)
    direction: Mapped[str] = mapped_column(String(5), nullable=False)  # above | below
    price: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    triggered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    triggered_price: Mapped[Decimal | None] = mapped_column(Numeric(28, 12))

    __table_args__ = (
        CheckConstraint("direction in ('above','below')", name="direction"),
        Index("ix_price_alerts_owner", "owner_id"),
    )
