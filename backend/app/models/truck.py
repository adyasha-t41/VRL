from datetime import datetime

from sqlmodel import Field, SQLModel

from app.models.enums import TruckStatus
from app.models.types import UtcDateTime


class Truck(SQLModel, table=True):
    """A truck with its current state and last known position."""

    __tablename__ = "trucks"

    truck_no: str = Field(primary_key=True)
    driver_id: int | None = Field(default=None, foreign_key="drivers.id")
    current_hub_id: int | None = Field(default=None, foreign_key="hubs.id")
    origin_hub_id: int | None = Field(default=None, foreign_key="hubs.id")
    destination_hub_id: int | None = Field(default=None, foreign_key="hubs.id")
    status: TruckStatus = TruckStatus.AT_HUB
    is_loaded: bool = False
    capacity_kg: int | None = None
    arrived_at_hub: datetime | None = Field(default=None, sa_type=UtcDateTime)
    planned_departure: datetime | None = Field(default=None, sa_type=UtcDateTime)
    ready_at: datetime | None = Field(default=None, sa_type=UtcDateTime)
    last_lat: float | None = None
    last_lng: float | None = None
    last_ping_at: datetime | None = Field(default=None, sa_type=UtcDateTime)
