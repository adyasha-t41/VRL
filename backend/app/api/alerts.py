from fastapi import APIRouter

from app import clock
from app.api.deps import SessionDep
from app.api.schemas import AlertOut
from app.models.enums import AlertStatus
from app.services import fleet

router = APIRouter()


@router.get("/alerts", response_model=list[AlertOut])
def get_alerts(
    session: SessionDep, status: AlertStatus | None = None, hub_id: int | None = None
) -> list[AlertOut]:
    """Alerts newest first, optionally by status or hub."""
    return fleet.list_alerts(session, clock.now(), status, hub_id)
