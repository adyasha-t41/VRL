from fastapi import APIRouter

from app import clock
from app.api.deps import SessionDep
from app.api.schemas import KpiOut
from app.services import kpis

router = APIRouter()


@router.get("/kpis", response_model=KpiOut)
def get_kpis(session: SessionDep, hub_id: int | None = None) -> KpiOut:
    """Dashboard numbers, optionally for one hub."""
    return kpis.build_kpis(session, clock.now(), hub_id)
