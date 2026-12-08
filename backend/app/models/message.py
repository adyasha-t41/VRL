from datetime import datetime

from sqlalchemy import Index
from sqlmodel import Field, SQLModel

from app import clock
from app.models.enums import MessageDirection, MessageStatus, OwnerRole
from app.models.types import UtcDateTime


class Message(SQLModel, table=True):
    """One WhatsApp message, sent or received (only logged in mock mode)."""

    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_phone_created_at", "phone", "created_at"),)

    id: int | None = Field(default=None, primary_key=True)
    created_at: datetime = Field(default_factory=clock.now, sa_type=UtcDateTime)
    direction: MessageDirection
    phone: str
    role: OwnerRole | None = None
    alert_id: int | None = Field(default=None, foreign_key="alerts.id", index=True)
    body: str
    status: MessageStatus
    provider_sid: str | None = None
