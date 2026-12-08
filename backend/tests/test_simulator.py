from datetime import timedelta

import pytest
from sqlmodel import Session, col, select

from app import clock
from app.config import settings
from app.database import engine
from app.models import Alert, Consignment, Event, Hub, Ping, Truck
from app.models.enums import AlertType, ConsignmentStatus, EventType, TruckStatus
from app.services import scheduler
from app.services.scheduler import run_sim_tick
from app.sim import seed_data as data
from app.sim import simulator
from tests.helpers import UNRESOLVED, advance, reseed

MOVER = data.MOVING_TRUCKS[0]
LEAVERS = data.LEAVING_TRUCKS


def run(minutes: int, step: int = 5) -> None:
    """Simulate the given minutes: time moves, then pings, rules and the notifier run."""
    for _ in range(minutes // step):
        advance(minutes=step)
        run_sim_tick(0.0)


def trucks() -> dict[str, Truck]:
    with Session(engine) as session:
        return {t.truck_no: t for t in session.exec(select(Truck))}


def open_alerts(truck_nos) -> set[tuple[str, AlertType]]:
    with Session(engine) as session:
        return {
            (a.truck_no, a.type)
            for a in session.exec(select(Alert))
            if a.status in UNRESOLVED and a.truck_no in truck_nos
        }


def eta_minutes(truck_no: str) -> int:
    from app.services.geo import haversine_km

    with Session(engine) as session:
        truck = session.get(Truck, truck_no)
        dest = session.get(Hub, truck.destination_hub_id)
        km = haversine_km(truck.last_lat, truck.last_lng, dest.latitude, dest.longitude)
    return round(km / settings.avg_speed_kmph * 60)


# ---- moving and arriving ----------------------------------------------------------


def test_a_moving_truck_arrives_and_its_parcels_are_delivered():
    start = trucks()[MOVER]
    dest_id = start.destination_hub_id
    run(eta_minutes(MOVER) + 60)
    arrived = trucks()[MOVER]
    assert (arrived.status, arrived.current_hub_id) == (TruckStatus.AT_HUB, dest_id)
    assert arrived.is_loaded is False and arrived.destination_hub_id is None
    with Session(engine) as session:
        parcels = session.exec(select(Consignment).where(Consignment.truck_no == MOVER)).all()
        arrivals = session.exec(
            select(Event).where(
                Event.truck_no == MOVER,
                Event.type == EventType.ARRIVED,
                Event.occurred_at > start.last_ping_at,
            )
        ).all()
    assert {p.status for p in parcels} == {ConsignmentStatus.DELIVERED}
    assert [(e.hub_id) for e in arrivals] == [dest_id]


def test_a_moving_truck_gets_closer_with_each_ping():
    with Session(engine) as session:
        dest = session.get(Hub, trucks()[MOVER].destination_hub_id)
    from app.services.geo import haversine_km

    def distance() -> float:
        t = trucks()[MOVER]
        return haversine_km(t.last_lat, t.last_lng, dest.latitude, dest.longitude)

    first = distance()
    run(60)
    assert first - distance() == pytest.approx(settings.avg_speed_kmph, rel=0.25)  # about 1 h


def test_the_same_run_gives_the_same_positions():
    def positions() -> dict[str, tuple[float, float]]:
        reseed()
        run(120)
        return {k: (t.last_lat, t.last_lng) for k, t in trucks().items()}

    assert positions() == positions()


# ---- leaving on schedule -----------------------------------------------------------


def test_trucks_depart_after_their_planned_time_plus_a_seeded_delay():
    planned = {k: trucks()[k].planned_departure for k in LEAVERS}
    run(4 * 60)
    with Session(engine) as session:
        for truck_no in LEAVERS:
            [departed] = session.exec(
                select(Event).where(
                    Event.truck_no == truck_no,
                    Event.type == EventType.DEPARTED,
                    Event.planned_departure == planned[truck_no],
                )
            ).all()
            earliest = planned[truck_no] + simulator._leave_delay(truck_no)
            assert earliest <= departed.occurred_at <= earliest + timedelta(minutes=5)
            now = trucks()[truck_no]  # on the road, or already delivered at its destination
            assert now.status == TruckStatus.IN_TRANSIT or not now.is_loaded


def test_the_delays_are_between_zero_and_twenty_minutes_and_differ_by_truck():
    delays = {simulator._leave_delay(k) for k in LEAVERS + data.MOVING_TRUCKS}
    assert all(timedelta(0) <= d <= timedelta(minutes=20) for d in delays)
    assert len(delays) > 1


def test_departures_feed_the_on_time_kpi():
    from app.services import kpis

    run(4 * 60)
    with Session(engine) as session:
        events = session.exec(
            select(Event).where(
                Event.type == EventType.DEPARTED,
                col(Event.occurred_at) > clock.now() - timedelta(hours=4),
            )
        ).all()
        assert len(events) == len(LEAVERS) and all(e.planned_departure for e in events)
        assert kpis.build_kpis(session, clock.now()).on_time_departure_pct is not None


# ---- the planted trucks and offline ------------------------------------------------


def test_the_planted_trucks_keep_their_alerts_for_two_simulated_hours():
    planted = set(data.PLANTED_TRUCKS)
    before_trucks = {k: trucks()[k] for k in planted}
    before = open_alerts(planted)
    assert len(before) == 5
    run(120)
    assert open_alerts(planted) == before
    for truck_no, old in before_trucks.items():
        now = trucks()[truck_no]
        assert (now.status, now.arrived_at_hub, now.current_hub_id) == (
            old.status,
            old.arrived_at_hub,
            old.current_hub_id,
        )
        assert (now.last_lat, now.last_lng) == (old.last_lat, old.last_lng)
        assert now.last_ping_at > old.last_ping_at  # still pinging


def test_the_stopped_truck_keeps_pinging_at_speed_zero_on_the_road():
    run(30)
    with Session(engine) as session:
        recent = session.exec(
            select(Ping)
            .where(Ping.truck_no == data.STOPPED_TRUCK)
            .order_by(col(Ping.ts).desc())
            .limit(6)
        ).all()
    assert {p.speed_kmph for p in recent} == {0.0}


def test_no_truck_goes_gps_offline_while_the_simulation_runs():
    run(3 * 60)
    with Session(engine) as session:
        offline = [a for a in session.exec(select(Alert)) if a.type == AlertType.GPS_OFFLINE]
        assert offline == []
        limit = clock.now() - timedelta(minutes=settings.gps_offline_min)
        assert all(t.last_ping_at > limit for t in session.exec(select(Truck)))


# ---- time, factor and pings per tick ------------------------------------------------


def test_the_factor_moves_the_clock_by_real_seconds_times_factor_minus_one(monkeypatch):
    fixed = clock.now()
    monkeypatch.setattr(clock, "now", lambda: fixed + clock._offset)  # no real time passes
    with Session(engine) as session:
        simulator.tick(session, real_elapsed_s=10, factor=60)
    assert clock.now() - fixed == timedelta(seconds=590)


def test_a_factor_of_one_does_not_touch_the_clock(monkeypatch):
    fixed = clock.now()
    monkeypatch.setattr(clock, "now", lambda: fixed + clock._offset)
    with Session(engine) as session:
        simulator.tick(session, real_elapsed_s=5, factor=1)
    assert clock.now() == fixed


def test_a_long_gap_sends_at_most_six_pings_per_truck():
    with Session(engine) as session:
        before = len(session.exec(select(Ping).where(Ping.truck_no == MOVER)).all())
    advance(hours=5)
    with Session(engine) as session:
        simulator.tick(session)
        after = len(session.exec(select(Ping).where(Ping.truck_no == MOVER)).all())
    assert after - before == simulator.MAX_PINGS_PER_TICK


def test_no_ping_is_sent_before_one_is_due():
    with Session(engine) as session:
        assert simulator.tick(session).pings == 0  # seeded pings are under 5 minutes old


def test_the_simulator_only_changes_trucks_through_pings():
    run(60)
    with Session(engine) as session:
        for truck in session.exec(select(Truck)):
            newest = session.exec(
                select(Ping).where(Ping.truck_no == truck.truck_no).order_by(col(Ping.ts).desc())
            ).first()
            if newest:
                assert (truck.last_ping_at, truck.last_lat, truck.last_lng) == (
                    newest.ts,
                    newest.latitude,
                    newest.longitude,
                )


def test_the_scheduler_job_runs_the_rules_and_notifier_in_mock_mode_only(monkeypatch):
    calls = []
    monkeypatch.setattr(scheduler.notifier, "notify", lambda session: calls.append("notify"))
    run_sim_tick(0.0)
    assert calls == ["notify"]
    monkeypatch.setattr(settings, "whatsapp_mode", "twilio")
    run_sim_tick(0.0)
    assert calls == ["notify"]  # twilio mode never sends from the simulation
