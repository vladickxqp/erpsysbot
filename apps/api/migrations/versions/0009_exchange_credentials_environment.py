"""exchange_credentials: one key per environment (demo / live)

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # keys sealed before this revision were bound without the environment and cannot be read any more;
    # the table was empty when this was written (no key had been entered yet)
    op.execute("DELETE FROM exchange_credentials")
    op.add_column("exchange_credentials", sa.Column("environment", sa.String(length=10), nullable=False))
    op.drop_constraint("pk_exchange_credentials", "exchange_credentials", type_="primary")
    op.create_primary_key("pk_exchange_credentials", "exchange_credentials", ["owner_id", "environment"])
    op.create_check_constraint(
        op.f("ck_exchange_credentials_environment"), "exchange_credentials", "environment in ('demo','live')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM exchange_credentials")
    op.drop_constraint(op.f("ck_exchange_credentials_environment"), "exchange_credentials", type_="check")
    op.drop_constraint("pk_exchange_credentials", "exchange_credentials", type_="primary")
    op.create_primary_key("pk_exchange_credentials", "exchange_credentials", ["owner_id"])
    op.drop_column("exchange_credentials", "environment")
