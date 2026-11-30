"""demo mode: bots and positions on Bybit Demo Trading, exchange order ids on positions

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for column in ("entry_order_id", "stop_order_id", "exit_order_id"):
        op.add_column("positions", sa.Column(column, sa.String(length=64), nullable=True))
    for table in ("bot_instances", "positions"):
        op.drop_constraint(op.f(f"ck_{table}_mode"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_mode"), table, "mode in ('paper','demo','live')")


def downgrade() -> None:
    op.execute("UPDATE bot_instances SET mode = 'paper', status = 'STOPPED' WHERE mode = 'demo'")
    op.execute("DELETE FROM positions WHERE mode = 'demo'")
    for table in ("bot_instances", "positions"):
        op.drop_constraint(op.f(f"ck_{table}_mode"), table, type_="check")
        op.create_check_constraint(op.f(f"ck_{table}_mode"), table, "mode in ('paper','live')")
    for column in ("exit_order_id", "stop_order_id", "entry_order_id"):
        op.drop_column("positions", column)
