import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, LargeBinary, String
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from vektor.core.db import Base, UpdatedMixin


class ExchangeCredential(UpdatedMixin, Base):
    """A user's exchange API key, encrypted with AES-GCM. The plain key and secret never leave the server."""

    __tablename__ = "exchange_credentials"
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    # demo = Bybit Demo Trading (play money), live = real account
    environment: Mapped[str] = mapped_column(String(10), primary_key=True)
    exchange: Mapped[str] = mapped_column(String(20), nullable=False)
    # nonce (12 bytes) + ciphertext of {"key": ..., "secret": ...}; bound to owner and exchange
    sealed: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_hint: Mapped[str] = mapped_column(String(12), nullable=False)
    # what the exchange reported at the last check: permissions, read_only, ip_bound, expires_at
    permissions: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    balance: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(200))

    __table_args__ = (CheckConstraint("environment in ('demo','live')", name="environment"),)
