import uuid

from sqlalchemy import CheckConstraint, Float, ForeignKey, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from vektor.core.db import Base, IdMixin, UpdatedMixin


class BacktestRun(IdMixin, UpdatedMixin, Base):
    """A backtest requested from the interface. Results are stored so they can be compared later."""

    __tablename__ = "backtest_results"
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    strategy_id: Mapped[str] = mapped_column(String(40), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(20), nullable=False)
    symbol: Mapped[str] = mapped_column(String(30), nullable=False)
    years: Mapped[int] = mapped_column(Integer, nullable=False)
    fee_rate: Mapped[float] = mapped_column(Float, nullable=False)
    slippage_rate: Mapped[float] = mapped_column(Float, nullable=False)
    train_share: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    error: Mapped[str | None] = mapped_column(String(200))
    # {"in_sample": metrics, "out_of_sample": metrics, "equity": [[t, v], ...], "trades": [...], "data": {...}}
    result: Mapped[dict | None] = mapped_column(JSONB)

    __table_args__ = (
        Index("ix_backtest_results_owner_created", "owner_id", "created_at"),
        CheckConstraint("status in ('queued','running','done','failed')", name="status"),
    )
