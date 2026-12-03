"""where a session and an account came from: IP address, country (from Cloudflare), device

IP addresses are kept 30 days, then cleared by the worker; country and device stay.

Revision ID: 0021
Revises: 0020
"""

import sqlalchemy as sa
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("sessions", sa.Column("ip", sa.String(45), nullable=True))
    op.add_column("sessions", sa.Column("country", sa.String(2), nullable=True))
    op.add_column("users", sa.Column("signup_ip", sa.String(45), nullable=True))
    op.add_column("users", sa.Column("signup_country", sa.String(2), nullable=True))
    op.add_column("users", sa.Column("signup_user_agent", sa.String(300), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "signup_user_agent")
    op.drop_column("users", "signup_country")
    op.drop_column("users", "signup_ip")
    op.drop_column("sessions", "country")
    op.drop_column("sessions", "ip")
