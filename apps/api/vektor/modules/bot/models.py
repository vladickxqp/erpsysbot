import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from vektor.core.db import Base, CreatedMixin, IdMixin, UpdatedMixin

STATUSES = ("STOPPED", "STARTING", "RUNNING", "PAUSED", "ERROR", "RISK_LOCKED")


class Bot(IdMixin, UpdatedMixin, Base):
    """One trading bot per user. Modes: paper (simulated fills), demo (orders on Bybit Demo Trading, play money).

    Live trading is not available in this release.
    """

    __tablename__ = "bot_instances"
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    mode: Mapped[str] = mapped_column(String(10), nullable=False, default="paper")
    status: Mapped[str] = mapped_column(String(15), nullable=False, default="STOPPED")
    status_reason: Mapped[str | None] = mapped_column(String(200))
    strategies: Mapped[list[str]] = mapped_column(ARRAY(String(40)), nullable=False)
    symbols: Mapped[list[str]] = mapped_column(ARRAY(String(30)), nullable=False)
    risk: Mapped[dict] = mapped_column(JSONB, nullable=False)  # validated RiskSettings values as strings
    last_tick_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # allowed (strategy, pair) combinations as "strategy|SYM/USDT"; None = every strategy on every pair
    combos: Mapped[list | None] = mapped_column(JSONB)
    # the research pipeline may choose the combinations (never risk, mode or limits)
    auto_manage: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # where long signals are traded: spot or USDT perpetual futures (shorts are always futures)
    market: Mapped[str] = mapped_column(String(5), nullable=False, default="spot", server_default="spot")

    __table_args__ = (
        CheckConstraint("mode in ('paper','demo','live')", name="mode"),
        CheckConstraint("status in ('STOPPED','STARTING','RUNNING','PAUSED','ERROR','RISK_LOCKED')", name="status"),
    )


class PaperAccount(IdMixin, UpdatedMixin, Base):
    """Virtual money, strictly separate from any real balance."""

    __tablename__ = "paper_accounts"
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    currency: Mapped[str] = mapped_column(String(10), nullable=False, default="USDT")
    initial_balance: Mapped[Decimal] = mapped_column(Numeric(28, 8), nullable=False)
    cash: Mapped[Decimal] = mapped_column(Numeric(28, 8), nullable=False)
    peak_equity: Mapped[Decimal] = mapped_column(Numeric(28, 8), nullable=False)
    day: Mapped[str | None] = mapped_column(String(10))  # UTC date of day_start_equity
    day_start_equity: Mapped[Decimal] = mapped_column(Numeric(28, 8), nullable=False)
    week: Mapped[str | None] = mapped_column(String(10))  # ISO week of week_start_equity, e.g. 2026-W49
    week_start_equity: Mapped[Decimal | None] = mapped_column(Numeric(28, 8))
    consecutive_losses: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_loss_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # capital the trade size is computed from; moves in steps (weekly or on a 5 % change), not on every tick
    risk_base: Mapped[Decimal | None] = mapped_column(Numeric(28, 8))
    risk_base_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Position(IdMixin, UpdatedMixin, Base):
    """A paper (later: live) position from entry to exit. Closed positions are the trade history."""

    __tablename__ = "positions"
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    mode: Mapped[str] = mapped_column(String(10), nullable=False)
    exchange: Mapped[str] = mapped_column(String(20), nullable=False)
    symbol: Mapped[str] = mapped_column(String(30), nullable=False)
    strategy_id: Mapped[str] = mapped_column(String(40), nullable=False)
    strategy_version: Mapped[str] = mapped_column(String(20), nullable=False)
    signal_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("trading_signals.id"))
    client_order_id: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="open")
    qty: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    entry_price: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    entry_fee: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    stop: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    take: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    initial_risk: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    checked_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    regime: Mapped[str | None] = mapped_column(String(30))
    exit_price: Mapped[Decimal | None] = mapped_column(Numeric(28, 12))
    exit_fee: Mapped[Decimal | None] = mapped_column(Numeric(28, 12))
    exit_reason: Mapped[str | None] = mapped_column(String(40))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pnl: Mapped[Decimal | None] = mapped_column(Numeric(28, 12))
    mfe: Mapped[Decimal | None] = mapped_column(Numeric(28, 12))  # best price seen while open
    mae: Mapped[Decimal | None] = mapped_column(Numeric(28, 12))  # worst price seen while open
    # exchange order ids (demo mode): entry, the resting stop-loss and the exit
    entry_order_id: Mapped[str | None] = mapped_column(String(64))
    stop_order_id: Mapped[str | None] = mapped_column(String(64))
    take_order_id: Mapped[str | None] = mapped_column(String(64))
    exit_order_id: Mapped[str | None] = mapped_column(String(64))
    # futures: direction, leverage of this trade, own money locked for it and the liquidation price
    market: Mapped[str] = mapped_column(String(5), nullable=False, default="spot", server_default="spot")
    side: Mapped[str] = mapped_column(String(5), nullable=False, default="long", server_default="long")
    leverage: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    margin: Mapped[Decimal | None] = mapped_column(Numeric(28, 12))
    liquidation: Mapped[Decimal | None] = mapped_column(Numeric(28, 12))
    # futures: funding paid (+) or received (-) while the position was open, part of its result
    funding: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False, default=0, server_default="0")

    __table_args__ = (
        Index("ix_positions_owner_status", "owner_id", "status"),
        Index("ix_positions_owner_closed", "owner_id", "closed_at"),
        CheckConstraint("status in ('opening','open','closed')", name="status"),
        CheckConstraint("mode in ('paper','demo','live')", name="mode"),
    )


class BotEvent(IdMixin, CreatedMixin, Base):
    """Every decision and state change with its reason: the activity feed and the decision inspector."""

    __tablename__ = "bot_events"
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    data: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)

    __table_args__ = (Index("ix_bot_events_owner_created", "owner_id", "created_at"),)
