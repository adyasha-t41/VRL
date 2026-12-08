from datetime import datetime

from sqlmodel import Field, SQLModel

from app import clock
from app.models.enums import ConsignmentStatus
from app.models.types import UtcDateTime


class Consignment(SQLModel, table=True):
    """A parcel, identified by its LR number, travelling on one truck."""

    __tablename__ = "consignments"

    lr_no: str = Field(primary_key=True)
    truck_no: str | None = Field(default=None, foreign_key="trucks.truck_no", index=True)
    origin_hub_id: int = Field(foreign_key="hubs.id")
    destination_hub_id: int = Field(foreign_key="hubs.id")
    customer_phone: str | None = None
    weight_kg: int | None = None
    status: ConsignmentStatus = ConsignmentStatus.BOOKED
    created_at: datetime = Field(default_factory=clock.now, sa_type=UtcDateTime)
