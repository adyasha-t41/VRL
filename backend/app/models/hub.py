from sqlmodel import Field, SQLModel


class Hub(SQLModel, table=True):
    """A VRL hub; its position is the geofence centre."""

    __tablename__ = "hubs"

    id: int | None = Field(default=None, primary_key=True)
    name: str = Field(unique=True)
    latitude: float
    longitude: float
    manager_name: str | None = None
    manager_phone: str | None = None
