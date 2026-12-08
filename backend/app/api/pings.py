from fastapi import APIRouter, HTTPException

from app.api.deps import SessionDep
from app.api.schemas import PingIn, PingOut
from app.models import Truck
from app.services import geofence

router = APIRouter()


@router.post("/pings", response_model=PingOut)
def post_ping(body: PingIn, session: SessionDep) -> PingOut:
    """Store a GPS ping and let the geofence confirm arrivals, departures and stops."""
    try:
        result = geofence.process_ping(
            session, body.truck_no, body.latitude, body.longitude, body.ts, body.speed_kmph
        )
    except geofence.TruckNotFound:
        raise HTTPException(status_code=404, detail="truck not found") from None
    truck = session.get(Truck, body.truck_no)
    return PingOut(
        stored=result.stored,
        status=truck.status,
        current_hub_id=truck.current_hub_id,
        events=result.events,
    )
