"""strategy_stages, strategy_decisions; bots: allowed (strategy, pair) combinations and automatic management

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "strategy_stages",
        sa.Column("strategy_id", sa.String(length=40), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("stage", sa.String(length=10), nullable=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
        sa.Column("allowed_states", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.PrimaryKeyConstraint("strategy_id", "symbol", name=op.f("pk_strategy_stages")),
    )
    op.create_table(
        "strategy_decisions",
        sa.Column("strategy_id", sa.String(length=40), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("stage_from", sa.String(length=10), nullable=False),
        sa.Column("stage_to", sa.String(length=10), nullable=False),
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("evidence", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_strategy_decisions")),
    )
    op.create_index("ix_strategy_decisions_created", "strategy_decisions", ["created_at"])
    op.add_column("bot_instances", sa.Column("combos", postgresql.JSONB(astext_type=sa.Text()), nullable=True))
    op.add_column(
        "bot_instances", sa.Column("auto_manage", sa.Boolean(), server_default=sa.text("false"), nullable=False)
    )


def downgrade() -> None:
    op.drop_column("bot_instances", "auto_manage")
    op.drop_column("bot_instances", "combos")
    op.drop_index("ix_strategy_decisions_created", table_name="strategy_decisions")
    op.drop_table("strategy_decisions")
    op.drop_table("strategy_stages")
