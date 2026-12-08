from fastapi import APIRouter, HTTPException

from app import clock
from app.api.deps import SessionDep
from app.api.schemas import TruckDetailOut, TruckOut
from app.services import fleet

router = APIRouter()


@router.get("/trucks", response_model=list[TruckOut])
def get_trucks(session: SessionDep, hub_id: int | None = None) -> list[TruckOut]:
    """All trucks; hub_id keeps those at, from or heading to that hub."""
    return fleet.list_trucks(session, clock.now(), hub_id)


@router.get("/trucks/{truck_no}", response_model=TruckDetailOut)
def get_truck(truck_no: str, session: SessionDep) -> TruckDetailOut:
    """One truck with its open alerts and parcels."""
    truck = fleet.get_truck_detail(session, clock.now(), truck_no)
    if truck is None:
        raise HTTPException(status_code=404, detail="truck not found")
    return truck
