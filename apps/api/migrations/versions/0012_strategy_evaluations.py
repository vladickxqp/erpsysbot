"""strategy_evaluations: stored verdicts of the research runs

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "strategy_evaluations",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("strategy_id", sa.String(length=40), nullable=False),
        sa.Column("strategy_version", sa.String(length=20), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("split_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("score", sa.Float(), nullable=False),
        sa.Column("status", sa.String(length=10), nullable=False),
        sa.Column("oos_trades", sa.Integer(), nullable=False),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_strategy_evaluations")),
    )
    op.create_index(
        "ix_strategy_evaluations_combo_created", "strategy_evaluations", ["strategy_id", "symbol", "created_at"]
    )
    op.create_index("ix_strategy_evaluations_run", "strategy_evaluations", ["run_id"])


def downgrade() -> None:
    op.drop_index("ix_strategy_evaluations_run", table_name="strategy_evaluations")
    op.drop_index("ix_strategy_evaluations_combo_created", table_name="strategy_evaluations")
    op.drop_table("strategy_evaluations")
