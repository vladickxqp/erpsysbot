"""derivatives_metrics: funding rate and open interest of the perpetual futures

Revision ID: 0017
Revises: 0016
"""

import sqlalchemy as sa
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "derivatives_metrics",
        sa.Column("exchange", sa.String(length=20), nullable=False),
        sa.Column("symbol", sa.String(length=30), nullable=False),
        sa.Column("metric", sa.String(length=10), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Numeric(32, 12), nullable=False),
        sa.PrimaryKeyConstraint("exchange", "symbol", "metric", "ts", name="pk_derivatives_metrics"),
    )


def downgrade() -> None:
    op.drop_table("derivatives_metrics")
