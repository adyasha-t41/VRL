from datetime import datetime

from sqlalchemy import Index
from sqlmodel import Field, SQLModel

from app import clock
from app.models.enums import AlertStatus, AlertType, DelayReason
from app.models.types import UtcDateTime


class Alert(SQLModel, table=True):
    """Something detected about a truck, tracked until resolved."""

    __tablename__ = "alerts"
    __table_args__ = (Index("ix_alerts_truck_no_status", "truck_no", "status"),)

    id: int | None = Field(default=None, primary_key=True)
    truck_no: str = Field(foreign_key="trucks.truck_no")
    hub_id: int | None = Field(default=None, foreign_key="hubs.id")
    type: AlertType
    status: AlertStatus = Field(default=AlertStatus.OPEN, index=True)
    reason: DelayReason | None = None
    escalation_level: int = 0
    notified_level: int | None = None
    created_at: datetime = Field(default_factory=clock.now, sa_type=UtcDateTime)
    last_notified_at: datetime | None = Field(default=None, sa_type=UtcDateTime)
    acknowledged_at: datetime | None = Field(default=None, sa_type=UtcDateTime)
    resolved_at: datetime | None = Field(default=None, sa_type=UtcDateTime)
