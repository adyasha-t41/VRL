from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlmodel import Session, col, func, select

from app.config import settings
from app.models import Consignment, Event, Hub, Ping, Truck
from app.models.enums import ConsignmentStatus, EventType, TruckStatus
from app.services.geo import haversine_km
from app.services.rules import stopped_since

AT_A_HUB = (TruckStatus.AT_HUB, TruckStatus.IN_WORKSHOP)


class TruckNotFound(Exception):
    """The ping names a truck that does not exist."""


@dataclass
class PingResult:
    """What one ping did: whether it was stored, and any hub events it confirmed."""

    stored: bool
    events: list[EventType] = field(default_factory=list)


def hub_at(hubs: list[Hub], lat: float, lng: float) -> Hub | None:
    """The nearest hub whose geofence contains the point, or None."""
    radius_km = settings.geofence_radius_m / 1000
    inside = [(haversine_km(lat, lng, h.latitude, h.longitude), h) for h in hubs]
    inside = [pair for pair in inside if pair[0] <= radius_km]
    return min(inside, key=lambda pair: pair[0])[1] if inside else None


def _newest_ping(session: Session, truck_no: str) -> Ping:
    """The ping with the latest timestamp."""
    return session.exec(
        select(Ping).where(Ping.truck_no == truck_no).order_by(col(Ping.ts).desc())
    ).first()


def _run_start(session: Session, truck_no: str, hubs: list[Hub], side: int | None) -> datetime:
    """Time of the oldest ping in the unbroken run on one side ending at the newest ping."""
    pings = session.exec(
        select(Ping).where(Ping.truck_no == truck_no).order_by(col(Ping.ts).desc())
    )
    start = None
    for ping in pings:
        found = hub_at(hubs, ping.latitude, ping.longitude)
        if (found.id if found else None) != side:
            break
        start = ping.ts
    return start


def _parcels(session: Session, truck_no: str) -> list[Consignment]:
    """The truck's parcels that are not delivered yet."""
    return list(
        session.exec(
            select(Consignment).where(
                Consignment.truck_no == truck_no,
                Consignment.status != ConsignmentStatus.DELIVERED,
            )
        )
    )


def _arrive(session: Session, truck: Truck, hub: Hub, since: datetime) -> None:
    """Record a confirmed arrival, move the truck's parcels, and unload an emptied truck."""
    session.add(
        Event(truck_no=truck.truck_no, hub_id=hub.id, type=EventType.ARRIVED, occurred_at=since)
    )
    truck.status = TruckStatus.AT_HUB
    truck.current_hub_id = hub.id
    truck.arrived_at_hub = since
    remaining = 0
    for parcel in _parcels(session, truck.truck_no):
        if parcel.destination_hub_id == hub.id:
            parcel.status = ConsignmentStatus.DELIVERED
        else:
            parcel.status = ConsignmentStatus.AT_HUB
            remaining += 1
    if remaining == 0 and hub.id == truck.destination_hub_id:
        truck.is_loaded = False
        truck.origin_hub_id = truck.destination_hub_id = truck.planned_departure = None


def _depart(session: Session, truck: Truck, since: datetime) -> None:
    """Record a confirmed departure with the planned time, and put the parcels on the road."""
    if truck.current_hub_id is not None:
        session.add(
            Event(
                truck_no=truck.truck_no,
                hub_id=truck.current_hub_id,
                type=EventType.DEPARTED,
                occurred_at=since,
                planned_departure=truck.planned_departure,
            )
        )
    truck.status = TruckStatus.IN_TRANSIT
    truck.current_hub_id = truck.arrived_at_hub = truck.planned_departure = None
    for parcel in _parcels(session, truck.truck_no):
        parcel.status = ConsignmentStatus.IN_TRANSIT


def _update_motion(session: Session, truck: Truck, newest: Ping) -> None:
    """Outside every hub: speed 0 long enough means stopped, any speed above 0 means moving."""
    if newest.speed_kmph is None:
        return
    if newest.speed_kmph > 0:
        if truck.status == TruckStatus.STOPPED:
            truck.status = TruckStatus.IN_TRANSIT
        return
    since = stopped_since(session, truck)
    window = timedelta(minutes=settings.stopped_confirm_min)
    if truck.status == TruckStatus.IN_TRANSIT and since and newest.ts - since >= window:
        truck.status = TruckStatus.STOPPED


def _decide(session: Session, truck: Truck, hubs: list[Hub]) -> list[EventType]:
    """Decide the truck's state from its pings; only a stable run on one side changes it."""
    newest = _newest_ping(session, truck.truck_no)
    here = hub_at(hubs, newest.latitude, newest.longitude)
    at_a_hub = truck.status in AT_A_HUB
    window = timedelta(minutes=settings.geofence_confirm_min)
    if here is not None:
        if at_a_hub and truck.current_hub_id == here.id:
            return []  # already there: leave arrived_at_hub and the story alone
        since = _run_start(session, truck.truck_no, hubs, here.id)
        if newest.ts - since < window:
            return []
        _arrive(session, truck, here, since)
        return [EventType.ARRIVED]
    if not at_a_hub:
        _update_motion(session, truck, newest)
        return []
    since = _run_start(session, truck.truck_no, hubs, None)
    if newest.ts - since < window:
        return []
    _depart(session, truck, since)
    return [EventType.DEPARTED]


def process_ping(
    session: Session,
    truck_no: str,
    lat: float,
    lng: float,
    ts: datetime,
    speed_kmph: float | None = None,
) -> PingResult:
    """Store a ping, refresh the truck's position, and confirm arrivals, departures and stops.

    Times come only from ts. A ping already stored for this truck and ts changes nothing.
    """
    truck = session.get(Truck, truck_no)
    if truck is None:
        raise TruckNotFound(truck_no)
    seen = session.exec(select(func.count()).where(Ping.truck_no == truck_no, Ping.ts == ts)).one()
    if seen:
        return PingResult(stored=False)
    session.add(Ping(truck_no=truck_no, latitude=lat, longitude=lng, ts=ts, speed_kmph=speed_kmph))
    if truck.last_ping_at is None or ts >= truck.last_ping_at:
        truck.last_lat, truck.last_lng, truck.last_ping_at = lat, lng, ts
    session.flush()
    events = _decide(session, truck, list(session.exec(select(Hub))))
    session.commit()
    return PingResult(stored=True, events=events)
