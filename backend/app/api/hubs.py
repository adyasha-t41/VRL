from fastapi import APIRouter

from app.api.deps import SessionDep
from app.api.schemas import HubOut
from app.services import fleet

router = APIRouter()


@router.get("/hubs", response_model=list[HubOut])
def get_hubs(session: SessionDep) -> list[HubOut]:
    """All hubs."""
    return fleet.list_hubs(session)
