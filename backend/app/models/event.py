from datetime import datetime

from sqlalchemy import Index
from sqlmodel import Field, SQLModel

from app.models.enums import EventType
from app.models.types import UtcDateTime


class Event(SQLModel, table=True):
    """A confirmed hub arrival or departure; written once, never edited."""

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_truck_no_occurred_at", "truck_no", "occurred_at"),)

    id: int | None = Field(default=None, primary_key=True)
    truck_no: str = Field(foreign_key="trucks.truck_no")
    hub_id: int = Field(foreign_key="hubs.id")
    type: EventType
    occurred_at: datetime = Field(sa_type=UtcDateTime)
    planned_departure: datetime | None = Field(default=None, sa_type=UtcDateTime)
