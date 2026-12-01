import uuid
from datetime import datetime

from sqlalchemy import DateTime, Float, Index, Integer, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from vektor.core.db import Base, CreatedMixin, IdMixin


class StrategyEvaluation(IdMixin, CreatedMixin, Base):
    """One measured verdict on a strategy for one pair. Rows are never changed: history shows how views moved."""

    __tablename__ = "strategy_evaluations"
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(40), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(20), nullable=False)
    symbol: Mapped[str] = mapped_column(String(30), nullable=False)
    params: Mapped[dict] = mapped_column(JSONB, nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    split_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)  # PASS | WATCH | REJECT | ERROR
    oos_trades: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # {"in_sample": metrics, "out_of_sample": metrics, "all": metrics, "by_regime": {...}, "exits": {...},
    #  "refused": {...}, "quality": parts/reasons/significance/monte_carlo, "data": data quality, "error": str}
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        Index("ix_strategy_evaluations_combo_created", "strategy_id", "symbol", "created_at"),
        Index("ix_strategy_evaluations_run", "run_id"),
    )
