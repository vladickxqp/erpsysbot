from datetime import datetime
from decimal import Decimal

from sqlalchemy import DateTime, Numeric, PrimaryKeyConstraint, String
from sqlalchemy.orm import Mapped, mapped_column

from vektor.core.db import Base


class Candle(Base):
    """Closed OHLCV candle. `ts` is the candle's open time (UTC). Never updated once stored."""

    __tablename__ = "candles"
    exchange: Mapped[str] = mapped_column(String(20))
    symbol: Mapped[str] = mapped_column(String(30))
    timeframe: Mapped[str] = mapped_column(String(5))
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    open: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    high: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    low: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    close: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    volume: Mapped[Decimal] = mapped_column(Numeric(32, 12), nullable=False)

    __table_args__ = (PrimaryKeyConstraint("exchange", "symbol", "timeframe", "ts", name="pk_candles"),)


class Instrument(Base):
    """Trading rules of a pair as published by the exchange."""

    __tablename__ = "instruments"
    exchange: Mapped[str] = mapped_column(String(20))
    symbol: Mapped[str] = mapped_column(String(30))
    base: Mapped[str] = mapped_column(String(15), nullable=False)
    quote: Mapped[str] = mapped_column(String(15), nullable=False)
    qty_step: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    min_qty: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    min_notional: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    price_tick: Mapped[Decimal] = mapped_column(Numeric(28, 12), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    __table_args__ = (PrimaryKeyConstraint("exchange", "symbol", name="pk_instruments"),)


class MarketDataMeta(Base):
    """When each series was last refreshed and from where: shown next to every number in the interface."""

    __tablename__ = "market_data_metadata"
    exchange: Mapped[str] = mapped_column(String(20))
    symbol: Mapped[str] = mapped_column(String(30))
    timeframe: Mapped[str] = mapped_column(String(5))
    last_candle_ts: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_sync_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_error: Mapped[str | None] = mapped_column(String(200))
    source: Mapped[str] = mapped_column(String(60), nullable=False)

    __table_args__ = (PrimaryKeyConstraint("exchange", "symbol", "timeframe", name="pk_market_data_metadata"),)


class DerivativesMetric(Base):
    """Public data of the perpetual futures: funding rate per 8 h, open interest (in coins) per 4 h."""

    __tablename__ = "derivatives_metrics"
    exchange: Mapped[str] = mapped_column(String(20))
    symbol: Mapped[str] = mapped_column(String(30))  # the spot pair the perpetual belongs to
    metric: Mapped[str] = mapped_column(String(10))  # funding | oi
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    value: Mapped[Decimal] = mapped_column(Numeric(32, 12), nullable=False)

    __table_args__ = (PrimaryKeyConstraint("exchange", "symbol", "metric", "ts", name="pk_derivatives_metrics"),)
