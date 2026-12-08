import random
from datetime import datetime, timedelta
from typing import NamedTuple

from sqlmodel import Session, delete, func, select

from app import clock
from app.config import settings
from app.database import create_db_and_tables, engine
from app.models import Alert, Consignment, Driver, Event, Hub, Ping, Truck
from app.models.enums import ConsignmentStatus, EventType, TruckStatus
from app.sim import seed_data as data


class Placed(NamedTuple):
    """A truck with the route its parcels follow."""

    truck: Truck
    origin: Hub
    dest: Hub


def _clear(session: Session) -> None:
    """Delete all rows, children first, so the seed can rerun."""
    for model in (Alert, Event, Ping, Consignment, Truck, Driver, Hub):
        session.execute(delete(model))


def _hubs() -> list[Hub]:
    """Build the five hubs; managers use demo_phone when set."""
    return [
        Hub(
            name=h.name,
            latitude=h.latitude,
            longitude=h.longitude,
            manager_name=h.manager,
            manager_phone=settings.resolve_phone(h.phone),
        )
        for h in data.HUBS
    ]


def _drivers() -> list[Driver]:
    """Build the drivers with fake phone numbers."""
    return [
        Driver(name=name, phone=f"+91980000{i:04d}")
        for i, name in enumerate(data.DRIVER_NAMES, start=1)
    ]


def _other(hubs: list[Hub], hub: Hub, rng: random.Random) -> Hub:
    """Pick a random hub different from the given one."""
    return rng.choice([h for h in hubs if h is not hub])


def _near(hub: Hub, rng: random.Random) -> tuple[float, float]:
    """A spot within ~150 m of the hub centre, inside the geofence."""
    return (
        hub.latitude + rng.uniform(-0.001, 0.001),
        hub.longitude + rng.uniform(-0.001, 0.001),
    )


def _at_hub(truck_no: str, hub: Hub, now: datetime, rng: random.Random, **fields) -> Truck:
    """A truck parked at a hub with a fresh ping."""
    lat, lng = _near(hub, rng)
    return Truck(
        truck_no=truck_no,
        current_hub_id=hub.id,
        last_lat=lat,
        last_lng=lng,
        last_ping_at=now - timedelta(minutes=rng.randint(0, 4)),
        **fields,
    )


def _planted(now: datetime, hubs: list[Hub], drivers: list[Driver], rng: random.Random):
    """The four demo trucks, in order: held, no driver, workshop, stopped."""
    hubballi, pune, bengaluru = hubs[0], hubs[1], hubs[2]
    held = _at_hub(
        data.HELD_TRUCK, pune, now, rng, driver_id=drivers[0].id, is_loaded=True,
        arrived_at_hub=now - timedelta(hours=6),
    )  # fmt: skip
    no_driver = _at_hub(
        data.NO_DRIVER_TRUCK, hubballi, now, rng, is_loaded=True,
        arrived_at_hub=now - timedelta(hours=3, minutes=30),
        planned_departure=now - timedelta(minutes=90),
    )  # fmt: skip
    workshop = _at_hub(
        data.WORKSHOP_TRUCK, bengaluru, now, rng, driver_id=drivers[1].id,
        status=TruckStatus.IN_WORKSHOP, arrived_at_hub=now - timedelta(days=1),
        ready_at=now - timedelta(hours=3),
    )  # fmt: skip
    lat, lng = data.HIGHWAY_SPOT
    stopped = Truck(
        truck_no=data.STOPPED_TRUCK, driver_id=drivers[2].id, status=TruckStatus.STOPPED,
        is_loaded=True, last_lat=lat, last_lng=lng, last_ping_at=now,
    )  # fmt: skip
    return [
        Placed(held, pune, _other(hubs, pune, rng)),
        Placed(no_driver, hubballi, _other(hubs, hubballi, rng)),
        Placed(workshop, bengaluru, bengaluru),
        Placed(stopped, bengaluru, hubballi),
    ]


def _moving(now: datetime, hubs: list[Hub], drivers: list[Driver], rng: random.Random):
    """Loaded trucks on the road between two hubs, with fresh pings."""
    placed = []
    for truck_no, driver in zip(data.MOVING_TRUCKS, drivers, strict=True):
        origin = rng.choice(hubs)
        dest = _other(hubs, origin, rng)
        frac = rng.uniform(0.2, 0.8)
        truck = Truck(
            truck_no=truck_no,
            driver_id=driver.id,
            status=TruckStatus.IN_TRANSIT,
            is_loaded=True,
            last_lat=origin.latitude + (dest.latitude - origin.latitude) * frac,
            last_lng=origin.longitude + (dest.longitude - origin.longitude) * frac,
            last_ping_at=now - timedelta(minutes=rng.randint(0, 4)),
        )
        placed.append(Placed(truck, origin, dest))
    return placed


def _leaving(now: datetime, hubs: list[Hub], drivers: list[Driver], rng: random.Random):
    """Loaded trucks at a hub, about to depart."""
    placed = []
    for truck_no, driver in zip(data.LEAVING_TRUCKS, drivers, strict=True):
        hub = rng.choice(hubs)
        truck = _at_hub(
            truck_no, hub, now, rng, driver_id=driver.id, is_loaded=True,
            arrived_at_hub=now - timedelta(minutes=rng.randint(20, 100)),
            planned_departure=now + timedelta(minutes=rng.randint(30, 120)),
        )  # fmt: skip
        placed.append(Placed(truck, hub, _other(hubs, hub, rng)))
    return placed


def _parked(now: datetime, hubs: list[Hub], rng: random.Random):
    """Empty trucks parked at a hub after delivering."""
    placed = []
    for truck_no in data.PARKED_TRUCKS:
        hub = rng.choice(hubs)
        truck = _at_hub(
            truck_no, hub, now, rng,
            arrived_at_hub=now - timedelta(minutes=rng.randint(60, 150)),
        )  # fmt: skip
        placed.append(Placed(truck, _other(hubs, hub, rng), hub))
    return placed


def _stopped_pings(now: datetime) -> list[Ping]:
    """80 minutes of speed-0 pings (every 5 min) for the stopped truck."""
    lat, lng = data.HIGHWAY_SPOT
    return [
        Ping(
            truck_no=data.STOPPED_TRUCK,
            latitude=lat,
            longitude=lng,
            ts=now - timedelta(minutes=5 * k),
            speed_kmph=0.0,
        )  # fmt: skip
        for k in range(17)
    ]


def _arrival_events(trucks: list[Truck]) -> list[Event]:
    """One arrived event per truck that is at a hub."""
    return [
        Event(
            truck_no=t.truck_no,
            hub_id=t.current_hub_id,
            type=EventType.ARRIVED,
            occurred_at=t.arrived_at_hub,
        )  # fmt: skip
        for t in trucks
        if t.current_hub_id and t.arrived_at_hub
    ]


def _consignments(
    now: datetime,
    hubs: list[Hub],
    rng: random.Random,
    planted: list[Placed],
    moving: list[Placed],
    leaving: list[Placed],
    parked: list[Placed],
) -> list[Consignment]:
    """About 40 parcels: on the planted, moving, leaving and parked trucks, plus unassigned."""
    status = ConsignmentStatus
    parcels: list[Consignment] = []

    def make(truck_no, origin, dest, state, n=1) -> None:
        for _ in range(n):
            seq = len(parcels) + 1
            phone = f"+91970000{seq:04d}" if rng.random() < 0.5 else None
            parcels.append(
                Consignment(
                    lr_no=f"LR{26120000 + seq}",
                    truck_no=truck_no,
                    origin_hub_id=origin.id,
                    destination_hub_id=dest.id,
                    customer_phone=phone,
                    status=state,
                    created_at=now - timedelta(hours=rng.randint(8, 72)),
                )  # fmt: skip
            )

    planted_load = [
        (4, status.LOADED),
        (2, status.LOADED),
        (0, status.LOADED),
        (3, status.IN_TRANSIT),
    ]
    for p, (n, state) in zip(planted, planted_load, strict=True):
        make(p.truck.truck_no, p.origin, p.dest, state, n)
    extra = set(rng.sample(range(len(moving)), 4))
    for i, p in enumerate(moving):
        make(p.truck.truck_no, p.origin, p.dest, status.IN_TRANSIT, 2 if i in extra else 1)
    for p in leaving:
        make(p.truck.truck_no, p.origin, p.dest, status.LOADED)
    for p in parked:
        make(p.truck.truck_no, p.origin, p.dest, status.DELIVERED)
    for _ in range(6):
        origin = rng.choice(hubs)
        make(None, origin, _other(hubs, origin, rng), status.BOOKED)
    return parcels


def seed_database(session: Session) -> None:
    """Clear everything and insert the demo data, relative to the current time."""
    now = clock.now()
    rng = random.Random(data.RANDOM_SEED)
    _clear(session)
    hubs, drivers = _hubs(), _drivers()
    session.add_all(hubs + drivers)
    session.flush()
    planted = _planted(now, hubs, drivers[:3], rng)
    moving = _moving(now, hubs, drivers[3:16], rng)
    leaving = _leaving(now, hubs, drivers[16:], rng)
    parked = _parked(now, hubs, rng)
    trucks = [p.truck for p in planted + moving + leaving + parked]
    session.add_all(trucks)
    session.flush()
    session.add_all(_stopped_pings(now) + _arrival_events(trucks))
    session.add_all(_consignments(now, hubs, rng, planted, moving, leaving, parked))
    session.commit()


def main() -> None:
    """Create tables if needed, reseed, and print row counts."""
    create_db_and_tables()
    with Session(engine) as session:
        seed_database(session)
        counts = {
            m.__tablename__: session.exec(select(func.count()).select_from(m)).one()
            for m in (Hub, Driver, Truck, Consignment, Ping, Event)
        }
    engine.dispose()
    print("Cleared existing data and seeded:", counts)


if __name__ == "__main__":
    main()
