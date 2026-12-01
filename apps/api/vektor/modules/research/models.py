import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String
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


class StrategyStage(Base):
    """Where a (strategy, pair) stands in the automatic pipeline: none -> paper -> demo, or paused.

    paper = followed forward through the scanner's signals (no orders), demo = traded by bots with automatic
    management switched on. Live is never set here.
    """

    __tablename__ = "strategy_stages"
    strategy_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(30), primary_key=True)
    stage: Mapped[str] = mapped_column(String(10), nullable=False)  # none | paper | demo | paused
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # market states (trend/volatility) the strategy may trade in; None = all
    allowed_states: Mapped[list | None] = mapped_column(JSONB)
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)


class StrategyDecision(IdMixin, CreatedMixin, Base):
    """Every change the automatic management made, with its reasons and the numbers behind them."""

    __tablename__ = "strategy_decisions"
    strategy_id: Mapped[str] = mapped_column(String(40), nullable=False)
    symbol: Mapped[str] = mapped_column(String(30), nullable=False)
    stage_from: Mapped[str] = mapped_column(String(10), nullable=False)
    stage_to: Mapped[str] = mapped_column(String(10), nullable=False)
    reasons: Mapped[list] = mapped_column(JSONB, nullable=False)
    evidence: Mapped[dict] = mapped_column(JSONB, nullable=False)

    __table_args__ = (Index("ix_strategy_decisions_created", "created_at"),)


class DiscoveryExperiment(IdMixin, CreatedMixin, Base):
    """One tried setting of a strategy on a pair. Rejected ones stay: they are the memory of the search."""

    __tablename__ = "discovery_experiments"
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(40), nullable=False)
    symbol: Mapped[str] = mapped_column(String(30), nullable=False)
    params: Mapped[dict] = mapped_column(JSONB, nullable=False)  # only the values that differ from the defaults
    params_key: Mapped[str] = mapped_column(String(300), nullable=False)
    # REJECTED_IN_SAMPLE | REJECT | WATCH | CANDIDATE | ERROR
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    reasons: Mapped[list] = mapped_column(JSONB, nullable=False)
    unseen_tested: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    score: Mapped[float | None] = mapped_column(Float)
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False)

    __table_args__ = (
        Index("ix_discovery_experiments_combo", "strategy_id", "symbol", "params_key", unique=True),
        Index("ix_discovery_experiments_created", "created_at"),
    )
