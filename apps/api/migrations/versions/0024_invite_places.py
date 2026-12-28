"""invitations for several people, consent to cookies

Revision ID: 0024
Revises: 0023
"""

import sqlalchemy as sa
from alembic import op

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

NAME = "ck_user_consents_kind"


def upgrade() -> None:
    op.add_column("invites", sa.Column("max_uses", sa.Integer(), server_default="1", nullable=False))
    op.add_column("invites", sa.Column("uses", sa.Integer(), server_default="0", nullable=False))
    op.execute("UPDATE invites SET uses = 1 WHERE used_at IS NOT NULL")
    op.drop_constraint(op.f(NAME), "user_consents", type_="check")
    op.create_check_constraint(op.f(NAME), "user_consents", "kind in ('terms','privacy','age','cookies')")


def downgrade() -> None:
    op.execute("DELETE FROM user_consents WHERE kind = 'cookies'")
    op.drop_constraint(op.f(NAME), "user_consents", type_="check")
    op.create_check_constraint(op.f(NAME), "user_consents", "kind in ('terms','privacy','age')")
    op.drop_column("invites", "uses")
    op.drop_column("invites", "max_uses")
