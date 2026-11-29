import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from vektor.core.db import Base, CreatedMixin, IdMixin


class TelegramLink(CreatedMixin, Base):
    __tablename__ = "telegram_links"
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    chat_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    username: Mapped[str | None] = mapped_column(String(64))


class TelegramLinkCode(CreatedMixin, Base):
    """One-time code shown in the web app; sending it to the bot proves the chat belongs to the account."""

    __tablename__ = "telegram_link_codes"
    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class Notification(IdMixin, CreatedMixin, Base):
    __tablename__ = "notifications"
    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    telegram_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    telegram_error: Mapped[str | None] = mapped_column(String(200))

    __table_args__ = (Index("ix_notifications_owner_created", "owner_id", "created_at"),)


class TelegramState(Base):
    """Offset of the last processed update, so a restart never handles a command twice."""

    __tablename__ = "telegram_state"
    id: Mapped[int] = mapped_column(primary_key=True)
    update_offset: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
