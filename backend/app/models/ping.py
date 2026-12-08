from datetime import datetime

from sqlalchemy import Index
from sqlmodel import Field, SQLModel

from app.models.types import UtcDateTime


class Ping(SQLModel, table=True):
    """One GPS reading from a truck; written once, never edited."""

    __tablename__ = "pings"
    __table_args__ = (Index("ix_pings_truck_no_ts", "truck_no", "ts"),)

    id: int | None = Field(default=None, primary_key=True)
    truck_no: str = Field(foreign_key="trucks.truck_no")
    latitude: float
    longitude: float
    ts: datetime = Field(sa_type=UtcDateTime)
    speed_kmph: float | None = None
