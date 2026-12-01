from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, Float, Index, Numeric, String, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from vektor.core.db import Base, CreatedMixin, IdMixin


class TradingSignal(IdMixin, CreatedMixin, Base):
    """A strategy candidate found by the scanner on closed candles. Market-wide (not per user).

    A signal is a proposal, not a trade: the Risk Manager decides per account whether it becomes one.
    """

    __tablename__ = "trading_signals"
    exchange: Mapped[str] = mapped_column(String(20), nullable=False)
    symbol: Mapped[str] = mapped_column(String(30), nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(40), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(20), nullable=False)
    timeframe: Mapped[str] = mapped_column(String(5), nullable=False)
    candle_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)  # close of the signal candle
    direction: Mapped[str] = mapped_column(String(5), nullable=False, default="long")
    entry: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    stop: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    take: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    rr_after_costs: Mapped[float] = mapped_column(Float, nullable=False)
    regime: Mapped[str] = mapped_column(String(30), nullable=False)
    regime_confidence: Mapped[float] = mapped_column(Float, nullable=False)
    checks: Mapped[list] = mapped_column(JSONB, nullable=False)
    # open -> hit_take | hit_stop | expired (decided later from candles, for honest signal statistics)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="open")
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    result_r: Mapped[float | None] = mapped_column(Float)

    __table_args__ = (
        UniqueConstraint("exchange", "symbol", "strategy_id", "candle_time", name="uq_trading_signals_candle"),
        Index("ix_trading_signals_created", "created_at"),
        CheckConstraint("status in ('open','hit_take','hit_stop','expired')", name="status"),
    )


class MarketState(Base):
    """The last known 4h market state per pair, kept so that a change can be reported once."""

    __tablename__ = "market_states"
    exchange: Mapped[str] = mapped_column(String(20), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(30), primary_key=True)
    state: Mapped[str] = mapped_column(String(40), nullable=False)  # trend/volatility
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
