from sqlmodel import Field, SQLModel


class Driver(SQLModel, table=True):
    """A truck driver."""

    __tablename__ = "drivers"

    id: int | None = Field(default=None, primary_key=True)
    name: str
    phone: str
