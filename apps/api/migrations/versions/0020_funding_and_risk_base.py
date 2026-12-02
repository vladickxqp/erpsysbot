"""positions.funding; paper_accounts.risk_base and risk_base_at

Revision ID: 0020
Revises: 0019
"""

import sqlalchemy as sa
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("positions", sa.Column("funding", sa.Numeric(28, 12), server_default="0", nullable=False))
    op.add_column("paper_accounts", sa.Column("risk_base", sa.Numeric(28, 8), nullable=True))
    op.add_column("paper_accounts", sa.Column("risk_base_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("paper_accounts", "risk_base_at")
    op.drop_column("paper_accounts", "risk_base")
    op.drop_column("positions", "funding")
