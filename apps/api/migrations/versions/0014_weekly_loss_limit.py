"""paper_accounts: equity at the start of the ISO week for the weekly loss limit

Revision ID: 0014
Revises: 0013
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("paper_accounts", sa.Column("week", sa.String(length=10), nullable=True))
    op.add_column("paper_accounts", sa.Column("week_start_equity", sa.Numeric(28, 8), nullable=True))


def downgrade() -> None:
    op.drop_column("paper_accounts", "week_start_equity")
    op.drop_column("paper_accounts", "week")
