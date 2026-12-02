"""futures: market, side, leverage, margin, liquidation on positions; market on bots

Revision ID: 0019
Revises: 0018
"""

import sqlalchemy as sa
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("positions", sa.Column("market", sa.String(length=5), server_default="spot", nullable=False))
    op.add_column("positions", sa.Column("side", sa.String(length=5), server_default="long", nullable=False))
    op.add_column("positions", sa.Column("leverage", sa.Integer(), server_default="1", nullable=False))
    op.add_column("positions", sa.Column("margin", sa.Numeric(28, 12), nullable=True))
    op.add_column("positions", sa.Column("liquidation", sa.Numeric(28, 12), nullable=True))
    op.add_column("bot_instances", sa.Column("market", sa.String(length=5), server_default="spot", nullable=False))


def downgrade() -> None:
    op.drop_column("bot_instances", "market")
    for col in ("liquidation", "margin", "leverage", "side", "market"):
        op.drop_column("positions", col)
