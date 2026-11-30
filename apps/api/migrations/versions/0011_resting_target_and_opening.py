"""positions: resting target order id; status 'opening' while an entry order is not yet confirmed

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("positions", sa.Column("take_order_id", sa.String(length=64), nullable=True))
    op.drop_constraint(op.f("ck_positions_status"), "positions", type_="check")
    op.create_check_constraint(op.f("ck_positions_status"), "positions", "status in ('opening','open','closed')")


def downgrade() -> None:
    op.execute("DELETE FROM positions WHERE status = 'opening'")
    op.drop_constraint(op.f("ck_positions_status"), "positions", type_="check")
    op.create_check_constraint(op.f("ck_positions_status"), "positions", "status in ('open','closed')")
    op.drop_column("positions", "take_order_id")
