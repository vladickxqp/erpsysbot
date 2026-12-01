"""discovery_experiments: every tried strategy setting with its verdict

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "discovery_experiments",
        sa.Column("run_id", sa.UUID(), nullable=False),
        sa.Column("strategy_id", sa.String(length=40), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("params_key", sa.String(length=300), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("reasons", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("unseen_tested", sa.Boolean(), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("detail", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_discovery_experiments")),
    )
    op.create_index(
        "ix_discovery_experiments_combo", "discovery_experiments", ["strategy_id", "symbol", "params_key"], unique=True
    )
    op.create_index("ix_discovery_experiments_created", "discovery_experiments", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_discovery_experiments_created", table_name="discovery_experiments")
    op.drop_index("ix_discovery_experiments_combo", table_name="discovery_experiments")
    op.drop_table("discovery_experiments")
