"""market_data

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:

    op.create_table(
        "candles",
        sa.Column("exchange", sa.String(length=20), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("timeframe", sa.String(length=5), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("open", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("high", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("low", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("close", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("volume", sa.Numeric(precision=32, scale=12), nullable=False),
        sa.PrimaryKeyConstraint("exchange", "symbol", "timeframe", "ts", name="pk_candles"),
    )
    op.create_table(
        "instruments",
        sa.Column("exchange", sa.String(length=20), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("base", sa.String(length=15), nullable=False),
        sa.Column("quote", sa.String(length=15), nullable=False),
        sa.Column("qty_step", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("min_qty", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("min_notional", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("price_tick", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("exchange", "symbol", name="pk_instruments"),
    )
    op.create_table(
        "market_data_metadata",
        sa.Column("exchange", sa.String(length=20), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("timeframe", sa.String(length=5), nullable=False),
        sa.Column("last_candle_ts", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_error", sa.String(length=200), nullable=True),
        sa.Column("source", sa.String(length=60), nullable=False),
        sa.PrimaryKeyConstraint("exchange", "symbol", "timeframe", name="pk_market_data_metadata"),
    )


def downgrade() -> None:

    op.drop_table("market_data_metadata")
    op.drop_table("instruments")
    op.drop_table("candles")
