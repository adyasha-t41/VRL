from datetime import timedelta

import pytest
from sqlmodel import Session, col, select

from app import clock
from app.config import settings
from app.database import engine
from app.models import Alert, Consignment, Event, Hub, Ping, Truck
from app.models.enums import AlertType, ConsignmentStatus, EventType, TruckStatus
from app.services import fleet
from app.services.geofence import TruckNotFound, hub_at, process_ping
from app.sim import seed_data as data
from tests.helpers import advance, run_rules, unresolved

MOVER = data.MOVING_TRUCKS[0]  # in transit with a route
LEAVER = data.LEAVING_TRUCKS[0]  # at a hub, loaded, planned departure ahead
M_PER_DEG = 111_195.0


_BASE = []


@pytest.fixture(autouse=True)
def base_time():
    """One fixed start per test, after every seeded ping, so t(n) is the same each call."""
    _BASE[:] = [clock.now() + timedelta(hours=1)]


def t(minutes: float):
    """The test's start plus some minutes."""
    return _BASE[0] + timedelta(minutes=minutes)


def truck(truck_no: str) -> Truck:
    with Session(engine) as session:
        return session.get(Truck, truck_no)


def hub(hub_id: int) -> Hub:
    with Session(engine) as session:
        return session.get(Hub, hub_id)


def near(h: Hub, metres: float) -> tuple[float, float]:
    """A point the given distance north of the hub centre."""
    return h.latitude + metres / M_PER_DEG, h.longitude


def send(truck_no: str, spot: tuple[float, float], minutes: float, speed: float | None = None):
    with Session(engine) as session:
        return process_ping(session, truck_no, spot[0], spot[1], t(minutes), speed)


def events(truck_no: str) -> list[Event]:
    """Events written by the test's pings (the seeded history is older)."""
    with Session(engine) as session:
        return list(
            session.exec(
                select(Event)
                .where(Event.truck_no == truck_no, Event.occurred_at >= t(-30))
                .order_by(col(Event.occurred_at))
            )
        )


def parcels(truck_no: str) -> list[Consignment]:
    with Session(engine) as session:
        return list(session.exec(select(Consignment).where(Consignment.truck_no == truck_no)))


def far(h: Hub) -> tuple[float, float]:
    return near(h, 5000)


# ---- the radius ------------------------------------------------------------------


def test_the_geofence_edge_is_the_configured_radius():
    with Session(engine) as session:
        hubs = list(session.exec(select(Hub)))
    pune = next(h for h in hubs if h.name == "Pune")
    assert hub_at(hubs, *near(pune, settings.geofence_radius_m - 5)) == pune
    assert hub_at(hubs, *near(pune, settings.geofence_radius_m + 5)) is None


# ---- arrival ---------------------------------------------------------------------


def test_arrival_needs_ten_minutes_inside_and_uses_the_first_inside_time():
    dest = hub(truck(MOVER).destination_hub_id)
    inside = near(dest, 100)
    assert send(MOVER, far(dest), 0).events == []
    send(MOVER, inside, 1)
    assert send(MOVER, inside, 10).events == []  # 9 minutes inside: not yet
    assert truck(MOVER).status == TruckStatus.IN_TRANSIT
    assert send(MOVER, inside, 11).events == [EventType.ARRIVED]
    moved = truck(MOVER)
    assert (moved.status, moved.current_hub_id) == (TruckStatus.AT_HUB, dest.id)
    assert moved.arrived_at_hub == t(1)
    [arrived] = events(MOVER)
    assert (arrived.type, arrived.hub_id, arrived.occurred_at) == (EventType.ARRIVED, dest.id, t(1))


def test_gps_jitter_across_the_edge_never_makes_an_event_until_a_stable_run():
    dest = hub(truck(MOVER).destination_hub_id)
    for step in range(12):  # flips in and out every 5 minutes for an hour
        spot = near(dest, 450 if step % 2 == 0 else 550)
        assert send(MOVER, spot, step * 5).events == []
    assert truck(MOVER).status == TruckStatus.IN_TRANSIT and events(MOVER) == []
    send(MOVER, near(dest, 300), 60)
    send(MOVER, near(dest, 300), 65)
    assert send(MOVER, near(dest, 300), 70).events == [EventType.ARRIVED]
    assert truck(MOVER).arrived_at_hub == t(60)  # the stable run, not the flapping before it


def test_pings_at_a_hub_the_truck_is_already_at_change_nothing():
    leaver = truck(LEAVER)
    h = hub(leaver.current_hub_id)
    before = (leaver.status, leaver.arrived_at_hub, leaver.current_hub_id)
    for minute in range(0, 40, 5):
        assert send(LEAVER, near(h, 100), minute).events == []
    after = truck(LEAVER)
    assert (after.status, after.arrived_at_hub, after.current_hub_id) == before
    assert events(LEAVER) == []  # no new arrived event for a truck already there


def test_seeded_trucks_keep_their_story_when_pinging_in_place():
    for truck_no in data.PLANTED_TRUCKS:
        before = truck(truck_no)
        spot = (before.last_lat, before.last_lng)
        speed = 0.0
        for minute in range(0, 35, 5):
            send(truck_no, spot, minute, speed)
        after = truck(truck_no)
        assert (after.status, after.arrived_at_hub, after.current_hub_id, after.is_loaded) == (
            before.status,
            before.arrived_at_hub,
            before.current_hub_id,
            before.is_loaded,
        )
        assert events(truck_no) == []
    run_rules()
    with Session(engine) as session:
        kinds = {(a.truck_no, a.type) for a in unresolved(session).values()}
    assert kinds == {
        (data.HELD_TRUCK, AlertType.HELD_AT_HUB),
        (data.NO_DRIVER_TRUCK, AlertType.HELD_AT_HUB),
        (data.NO_DRIVER_TRUCK, AlertType.DEPARTURE_DELAYED),
        (data.WORKSHOP_TRUCK, AlertType.READY_NOT_DISPATCHED),
        (data.STOPPED_TRUCK, AlertType.STOPPED_ON_ROUTE),
    }


# ---- departure -------------------------------------------------------------------


def test_departure_needs_ten_minutes_outside_and_copies_the_planned_time():
    before = truck(LEAVER)
    h = hub(before.current_hub_id)
    outside = far(h)
    send(LEAVER, outside, 0)
    assert send(LEAVER, outside, 5).events == []
    assert truck(LEAVER).status == TruckStatus.AT_HUB
    assert send(LEAVER, outside, 10).events == [EventType.DEPARTED]
    after = truck(LEAVER)
    assert after.status == TruckStatus.IN_TRANSIT
    assert (after.current_hub_id, after.arrived_at_hub, after.planned_departure) == (None,) * 3
    departed = events(LEAVER)[-1]
    assert (departed.type, departed.hub_id) == (EventType.DEPARTED, h.id)
    assert departed.occurred_at == t(0)
    assert departed.planned_departure == before.planned_departure
    assert {p.status for p in parcels(LEAVER)} == {ConsignmentStatus.IN_TRANSIT}


def test_a_ping_back_inside_restarts_the_departure_window():
    h = hub(truck(LEAVER).current_hub_id)
    send(LEAVER, far(h), 0)
    send(LEAVER, near(h, 100), 5)
    send(LEAVER, far(h), 10)
    assert send(LEAVER, far(h), 15).events == []
    assert send(LEAVER, far(h), 20).events == [EventType.DEPARTED]
    assert events(LEAVER)[-1].occurred_at == t(10)


# ---- stopped and moving again ----------------------------------------------------


def test_stopped_after_ten_minutes_at_speed_zero_and_moving_again_with_speed():
    dest = hub(truck(MOVER).destination_hub_id)
    spot = far(dest)
    send(MOVER, spot, 0, 0.0)
    send(MOVER, spot, 5, 0.0)
    assert send(MOVER, spot, 9, 0.0).events == []
    assert truck(MOVER).status == TruckStatus.IN_TRANSIT
    send(MOVER, spot, 10, 0.0)
    assert truck(MOVER).status == TruckStatus.STOPPED
    send(MOVER, spot, 15, 40.0)
    assert truck(MOVER).status == TruckStatus.IN_TRANSIT


def test_an_unknown_speed_never_changes_the_motion_state():
    dest = hub(truck(MOVER).destination_hub_id)
    for minute in range(0, 30, 5):
        send(MOVER, far(dest), minute, None)
    assert truck(MOVER).status == TruckStatus.IN_TRANSIT


def test_stopped_status_leads_to_the_stopped_on_route_alert_after_an_hour():
    dest = hub(truck(MOVER).destination_hub_id)
    for minute in range(0, 70, 5):
        send(MOVER, far(dest), minute, 0.0)
    assert truck(MOVER).status == TruckStatus.STOPPED
    advance(hours=3)
    run_rules()
    with Session(engine) as session:
        types = {a.type for a in session.exec(select(Alert).where(Alert.truck_no == MOVER))}
    assert AlertType.STOPPED_ON_ROUTE in types


def test_speed_zero_inside_a_hub_is_not_a_stop():
    h = hub(truck(LEAVER).current_hub_id)
    for minute in range(0, 40, 5):
        send(LEAVER, near(h, 100), minute, 0.0)
    assert truck(LEAVER).status == TruckStatus.AT_HUB


# ---- parcels and the truck after arrival ------------------------------------------


def test_arrival_at_the_destination_delivers_the_parcels_and_empties_the_truck():
    mover = truck(MOVER)
    dest = hub(mover.destination_hub_id)
    assert all(p.status == ConsignmentStatus.IN_TRANSIT for p in parcels(MOVER))
    for minute in (0, 5, 10):
        send(MOVER, near(dest, 100), minute)
    assert {p.status for p in parcels(MOVER)} == {ConsignmentStatus.DELIVERED}
    assert all(p.truck_no == MOVER for p in parcels(MOVER))  # the truck stays on the record
    after = truck(MOVER)
    assert after.is_loaded is False
    assert (after.origin_hub_id, after.destination_hub_id, after.planned_departure) == (None,) * 3
    assert after.status == TruckStatus.AT_HUB


def test_a_stop_at_another_hub_leaves_the_parcels_on_the_truck_and_still_counted():
    mover = truck(MOVER)
    with Session(engine) as session:
        other = next(h for h in session.exec(select(Hub)) if h.id != mover.destination_hub_id)
        load_before = fleet.list_trucks(session, clock.now())
    for minute in (0, 5, 10):
        send(MOVER, near(other, 100), minute)
    after = truck(MOVER)
    assert (after.status, after.is_loaded, after.destination_hub_id) == (
        TruckStatus.AT_HUB,
        True,
        mover.destination_hub_id,
    )
    assert {p.status for p in parcels(MOVER)} == {ConsignmentStatus.AT_HUB}
    with Session(engine) as session:
        row = next(r for r in fleet.list_trucks(session, clock.now()) if r.truck_no == MOVER)
    old = next(r for r in load_before if r.truck_no == MOVER)
    assert (row.parcel_count, row.load_pct) == (old.parcel_count, old.load_pct)


def test_only_the_parcels_for_this_hub_are_delivered_and_the_truck_stays_loaded():
    mover = truck(MOVER)
    dest = hub(mover.destination_hub_id)
    with Session(engine) as session:
        first = session.exec(
            select(Consignment)
            .where(Consignment.truck_no == MOVER)
            .order_by(col(Consignment.lr_no))
        ).first()
        other = next(h for h in session.exec(select(Hub)) if h.id != dest.id)
        first.destination_hub_id = other.id
        session.commit()
    for minute in (0, 5, 10):
        send(MOVER, near(dest, 100), minute)
    statuses = [p.status for p in parcels(MOVER)]
    assert statuses.count(ConsignmentStatus.AT_HUB) == 1
    assert statuses.count(ConsignmentStatus.DELIVERED) == len(statuses) - 1
    assert truck(MOVER).is_loaded is True  # one parcel is still on board


# ---- repeats, order, errors -------------------------------------------------------


def test_a_repeated_ping_changes_nothing():
    dest = hub(truck(MOVER).destination_hub_id)
    first = [send(MOVER, near(dest, 100), m) for m in (0, 5, 10)]
    assert first[-1].events == [EventType.ARRIVED]
    with Session(engine) as session:
        pings = len(session.exec(select(Ping).where(Ping.truck_no == MOVER)).all())
    rows = [(e.type, e.occurred_at) for e in events(MOVER)]
    snapshot = truck(MOVER)
    again = send(MOVER, near(dest, 100), 10)
    assert (again.stored, again.events) == (False, [])
    with Session(engine) as session:
        assert len(session.exec(select(Ping).where(Ping.truck_no == MOVER)).all()) == pings
    assert [(e.type, e.occurred_at) for e in events(MOVER)] == rows
    assert truck(MOVER) == snapshot


def test_more_pings_after_arrival_do_not_make_a_second_event():
    dest = hub(truck(MOVER).destination_hub_id)
    for minute in range(0, 60, 5):
        send(MOVER, near(dest, 100), minute)
    assert [e.type for e in events(MOVER)].count(EventType.ARRIVED) == 1
    assert truck(MOVER).arrived_at_hub == t(0)


def test_an_older_ping_is_stored_but_does_not_move_the_last_position_back():
    dest = hub(truck(MOVER).destination_hub_id)
    send(MOVER, far(dest), 10)
    send(MOVER, near(dest, 2000), 5)
    assert truck(MOVER).last_ping_at == t(10)
    assert truck(MOVER).last_lat == far(dest)[0]


def test_a_ping_updates_the_position_and_time():
    dest = hub(truck(MOVER).destination_hub_id)
    send(MOVER, far(dest), 0, 55.0)
    moved = truck(MOVER)
    assert (moved.last_lat, moved.last_lng, moved.last_ping_at) == (*far(dest), t(0))


def test_an_unknown_truck_is_an_error():
    with Session(engine) as session, pytest.raises(TruckNotFound):
        process_ping(session, "XX00XX0000", 12.0, 77.0, t(0))
