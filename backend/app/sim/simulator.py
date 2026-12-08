import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlmodel import Session, func, select

from app import clock
from app.config import settings
from app.models import Hub, Ping, Truck
from app.models.enums import TruckStatus
from app.services.geo import haversine_km
from app.services.geofence import hub_at, process_ping
from app.sim import seed_data as data

MAX_PINGS_PER_TICK = 6  # per truck; at a very high factor trucks lag behind the clock
LEAVE_DELAY_MAX_MIN = 20
JITTER_DEG = 0.0008  # about 90 m
ARRIVAL_SPREAD_DEG = 0.001  # keeps arrival pings inside the 500 m geofence


@dataclass
class TickResult:
    """What one tick did."""

    pings: int = 0


def _rng(*parts: object) -> random.Random:
    """A generator seeded from the run seed and the parts, so a ping always jitters the same way."""
    return random.Random(":".join(str(p) for p in (data.RANDOM_SEED, *parts)))


def _leave_delay(truck_no: str) -> timedelta:
    """The truck's seeded delay after its planned departure."""
    return timedelta(minutes=_rng("delay", truck_no).randint(0, LEAVE_DELAY_MAX_MIN))


def _is_moving(truck: Truck, hubs: dict[int, Hub], when: datetime) -> bool:
    """True if the truck should drive toward its destination at this ping time."""
    if truck.truck_no in data.PLANTED_TRUCKS or truck.destination_hub_id not in hubs:
        return False
    if truck.last_lat is None or truck.last_lng is None:
        return False
    if truck.status == TruckStatus.IN_TRANSIT:
        return True
    if truck.status != TruckStatus.AT_HUB or not truck.is_loaded:
        return False
    if hub_at(list(hubs.values()), truck.last_lat, truck.last_lng) is None:
        return True  # already left the hub, departure still being confirmed
    due = truck.planned_departure
    return due is not None and when >= due + _leave_delay(truck.truck_no)


def _drive(truck: Truck, dest: Hub, rng: random.Random) -> tuple[float, float, float]:
    """One ping interval toward the destination: position and speed, or park inside the hub."""
    speed = settings.avg_speed_kmph * rng.uniform(0.9, 1.1)
    step_km = speed * settings.sim_ping_interval_min / 60
    remaining = haversine_km(truck.last_lat, truck.last_lng, dest.latitude, dest.longitude)
    if remaining <= step_km:
        spread = ARRIVAL_SPREAD_DEG
        return (
            dest.latitude + rng.uniform(-spread, spread),
            dest.longitude + rng.uniform(-spread, spread),
            0.0,
        )
    frac = step_km / remaining
    lat = truck.last_lat + (dest.latitude - truck.last_lat) * frac
    lng = truck.last_lng + (dest.longitude - truck.last_lng) * frac
    return (
        lat + rng.uniform(-JITTER_DEG, JITTER_DEG),
        lng + rng.uniform(-JITTER_DEG, JITTER_DEG),
        speed,
    )


def _next_ping(
    session: Session, truck: Truck, hubs: dict[int, Hub], when: datetime
) -> tuple[float, float, float]:
    """Where the truck is and how fast it goes at this ping time."""
    if _is_moving(truck, hubs, when):
        count = session.exec(select(func.count()).where(Ping.truck_no == truck.truck_no)).one()
        return _drive(truck, hubs[truck.destination_hub_id], _rng("jitter", truck.truck_no, count))
    if truck.last_lat is None or truck.last_lng is None:
        hub = hubs.get(truck.current_hub_id) or next(iter(hubs.values()))
        return hub.latitude, hub.longitude, 0.0
    return truck.last_lat, truck.last_lng, 0.0  # parked, planted or stopped: stay where it is


def _due_times(truck: Truck, now: datetime) -> list[datetime]:
    """Ping times since the truck's last ping, one per interval, newest few only."""
    step = timedelta(minutes=settings.sim_ping_interval_min)
    if truck.last_ping_at is None:
        return [now]
    times, when = [], truck.last_ping_at + step
    while when <= now:
        times.append(when)
        when += step
    return times[-MAX_PINGS_PER_TICK:]


def tick(session: Session, real_elapsed_s: float = 0.0, factor: float = 1.0) -> TickResult:
    """Advance the simulated clock, then send every truck the pings that are due.

    The clock moves by real_elapsed_s * (factor - 1) on top of real time. Trucks are only
    changed through process_ping.
    """
    if factor != 1 and real_elapsed_s > 0:
        clock.advance(timedelta(seconds=real_elapsed_s * (factor - 1)))
    now = clock.now()
    hubs = {h.id: h for h in session.exec(select(Hub))}
    result = TickResult()
    for truck_no in session.exec(select(Truck.truck_no).order_by(Truck.truck_no)).all():
        truck = session.get(Truck, truck_no)
        for when in _due_times(truck, now):
            lat, lng, speed = _next_ping(session, truck, hubs, when)
            ping = process_ping(session, truck_no, lat, lng, when, speed)
            result.pings += ping.stored
            session.refresh(truck)
    return result
