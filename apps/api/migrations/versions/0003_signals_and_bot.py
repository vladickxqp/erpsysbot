"""signals_and_bot

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:

    op.create_table(
        "trading_signals",
        sa.Column("exchange", sa.String(length=20), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("strategy_id", sa.String(length=40), nullable=False),
        sa.Column("strategy_version", sa.String(length=20), nullable=False),
        sa.Column("timeframe", sa.String(length=5), nullable=False),
        sa.Column("candle_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("direction", sa.String(length=5), nullable=False),
        sa.Column("entry", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("stop", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("take", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("rr_after_costs", sa.Float(), nullable=False),
        sa.Column("regime", sa.String(length=30), nullable=False),
        sa.Column("regime_confidence", sa.Float(), nullable=False),
        sa.Column("checks", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result_r", sa.Float(), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "status in ('open','hit_take','hit_stop','expired')", name=op.f("ck_trading_signals_status")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trading_signals")),
        sa.UniqueConstraint("exchange", "symbol", "strategy_id", "candle_time", name="uq_trading_signals_candle"),
    )
    op.create_index("ix_trading_signals_created", "trading_signals", ["created_at"], unique=False)
    op.create_table(
        "bot_events",
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("data", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_bot_events_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bot_events")),
    )
    op.create_index("ix_bot_events_owner_created", "bot_events", ["owner_id", "created_at"], unique=False)
    op.create_table(
        "bot_instances",
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("mode", sa.String(length=10), nullable=False),
        sa.Column("status", sa.String(length=15), nullable=False),
        sa.Column("status_reason", sa.String(length=200), nullable=True),
        sa.Column("strategies", postgresql.ARRAY(sa.String(length=40)), nullable=False),
        sa.Column("symbols", postgresql.ARRAY(sa.String(length=30)), nullable=False),
        sa.Column("risk", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("last_tick_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("mode in ('paper','live')", name=op.f("ck_bot_instances_mode")),
        sa.CheckConstraint(
            "status in ('STOPPED','STARTING','RUNNING','PAUSED','ERROR','RISK_LOCKED')",
            name=op.f("ck_bot_instances_status"),
        ),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_bot_instances_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bot_instances")),
        sa.UniqueConstraint("owner_id", name=op.f("uq_bot_instances_owner_id")),
    )
    op.create_table(
        "paper_accounts",
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("currency", sa.String(length=10), nullable=False),
        sa.Column("initial_balance", sa.Numeric(precision=28, scale=8), nullable=False),
        sa.Column("cash", sa.Numeric(precision=28, scale=8), nullable=False),
        sa.Column("peak_equity", sa.Numeric(precision=28, scale=8), nullable=False),
        sa.Column("day", sa.String(length=10), nullable=True),
        sa.Column("day_start_equity", sa.Numeric(precision=28, scale=8), nullable=False),
        sa.Column("consecutive_losses", sa.Integer(), nullable=False),
        sa.Column("last_loss_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_paper_accounts_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_paper_accounts")),
        sa.UniqueConstraint("owner_id", name=op.f("uq_paper_accounts_owner_id")),
    )
    op.create_table(
        "positions",
        sa.Column("owner_id", sa.UUID(), nullable=False),
        sa.Column("mode", sa.String(length=10), nullable=False),
        sa.Column("exchange", sa.String(length=20), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("strategy_id", sa.String(length=40), nullable=False),
        sa.Column("strategy_version", sa.String(length=20), nullable=False),
        sa.Column("signal_id", sa.UUID(), nullable=True),
        sa.Column("client_order_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("qty", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("entry_price", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("entry_fee", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("stop", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("take", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("initial_risk", sa.Numeric(precision=28, scale=12), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("checked_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("regime", sa.String(length=30), nullable=True),
        sa.Column("exit_price", sa.Numeric(precision=28, scale=12), nullable=True),
        sa.Column("exit_fee", sa.Numeric(precision=28, scale=12), nullable=True),
        sa.Column("exit_reason", sa.String(length=40), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pnl", sa.Numeric(precision=28, scale=12), nullable=True),
        sa.Column("mfe", sa.Numeric(precision=28, scale=12), nullable=True),
        sa.Column("mae", sa.Numeric(precision=28, scale=12), nullable=True),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("mode in ('paper','live')", name=op.f("ck_positions_mode")),
        sa.CheckConstraint("status in ('open','closed')", name=op.f("ck_positions_status")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_positions_owner_id_users"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["signal_id"], ["trading_signals.id"], name=op.f("fk_positions_signal_id_trading_signals")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_positions")),
        sa.UniqueConstraint("client_order_id", name=op.f("uq_positions_client_order_id")),
    )
    op.create_index("ix_positions_owner_closed", "positions", ["owner_id", "closed_at"], unique=False)
    op.create_index("ix_positions_owner_status", "positions", ["owner_id", "status"], unique=False)


def downgrade() -> None:

    op.drop_index("ix_positions_owner_status", table_name="positions")
    op.drop_index("ix_positions_owner_closed", table_name="positions")
    op.drop_table("positions")
    op.drop_table("paper_accounts")
    op.drop_table("bot_instances")
    op.drop_index("ix_bot_events_owner_created", table_name="bot_events")
    op.drop_table("bot_events")
    op.drop_index("ix_trading_signals_created", table_name="trading_signals")
    op.drop_table("trading_signals")
