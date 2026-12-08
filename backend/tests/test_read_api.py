import sqlite3
from collections import Counter
from contextlib import closing
from datetime import timedelta

import pytest
from sqlmodel import Session, select

from app import clock
from app.config import settings
from app.database import engine
from app.models import Consignment, Event, Hub, Truck
from app.models.enums import ConsignmentStatus, EventType
from tests.helpers import KA01, KA22, KA25, MH, reseed


def _trucks(client) -> dict:
    return {t["truck_no"]: t for t in client.get("/trucks").json()}


def test_every_read_endpoint_returns_200(client):
    for path in ["/health", "/hubs", "/trucks", f"/trucks/{MH}", "/alerts", "/kpis", "/messages"]:
        assert client.get(path).status_code == 200, path


def test_hubs(client):
    hubs = client.get("/hubs").json()
    assert [h["name"] for h in hubs] == ["Hubballi", "Pune", "Bengaluru", "Belgaum", "Hyderabad"]
    assert all(h["manager_name"] and h["manager_phone"] for h in hubs)
    assert all(isinstance(h["latitude"], float) for h in hubs)


def test_truck_counts_and_status_mix_match_the_database(client):
    trucks = _trucks(client)
    assert len(trucks) == 25
    with Session(engine) as s:
        expected = Counter(t.status.value for t in s.exec(select(Truck)))
    assert Counter(t["status"] for t in trucks.values()) == expected
    assert expected == {"in_transit": 13, "at_hub": 10, "in_workshop": 1, "stopped": 1}


def test_held_truck_shows_six_hours_at_pune(client):
    t = _trucks(client)[MH]
    assert (t["hub_name"], t["status"], t["is_loaded"], t["is_idle"]) == (
        "Pune",
        "at_hub",
        True,
        True,
    )
    assert 360 <= t["minutes_at_hub"] <= 361
    assert 55 <= t["load_pct"] <= 56.5
    assert t["driver_name"] and t["origin_hub_name"] == "Pune" and t["eta_minutes"] is None


def test_no_driver_truck(client):
    t = _trucks(client)[KA25]
    assert (t["hub_name"], t["driver_name"], t["is_idle"]) == ("Hubballi", None, True)
    assert 80 <= t["load_pct"] <= 81.5


def test_workshop_truck(client):
    t = _trucks(client)[KA22]
    assert (t["status"], t["is_loaded"], t["load_pct"], t["is_idle"]) == (
        "in_workshop",
        False,
        0,
        False,
    )
    assert t["ready_at"] is not None


def test_stopped_truck_has_route_eta_and_fresh_ping(client):
    t = _trucks(client)[KA01]
    assert (t["status"], t["hub_name"]) == ("stopped", None)
    assert (t["origin_hub_name"], t["destination_hub_name"]) == ("Bengaluru", "Hubballi")
    assert t["eta_minutes"] > 0 and t["minutes_since_ping"] == 0


def test_loads_capacities_and_weights_are_in_range(client):
    trucks = _trucks(client).values()
    loaded = [t for t in trucks if t["is_loaded"]]
    assert len(loaded) == 20
    assert all(20 <= t["load_pct"] <= 100 for t in loaded)
    assert all(0 <= t["load_pct"] <= 100 for t in trucks if t["load_pct"] is not None)
    with Session(engine) as s:
        caps = [t.capacity_kg for t in s.exec(select(Truck))]
        weights = [c.weight_kg for c in s.exec(select(Consignment))]
    assert all(7000 <= c <= 16000 for c in caps)
    assert all(50 <= w <= 1500 for w in weights)


def test_routes_and_etas(client):
    trucks = _trucks(client).values()
    assert all(bool(t["origin_hub_name"]) == t["is_loaded"] for t in trucks)
    assert all(t["eta_minutes"] > 0 for t in trucks if t["status"] == "in_transit")
    assert all(t["eta_minutes"] is None for t in trucks if t["status"] in ("at_hub", "in_workshop"))


def test_parcel_count_matches_the_database(client):
    on_truck = (ConsignmentStatus.LOADED, ConsignmentStatus.IN_TRANSIT)
    with Session(engine) as s:
        parcels = s.exec(select(Consignment)).all()
    for truck_no, t in _trucks(client).items():
        expected = sum(1 for p in parcels if p.truck_no == truck_no and p.status in on_truck)
        assert t["parcel_count"] == expected


def test_truck_detail_and_404(client):
    detail = client.get(f"/trucks/{MH}").json()
    assert [a["type"] for a in detail["alerts"]] == ["held_at_hub"]
    assert len(detail["consignments"]) == detail["parcel_count"] > 0
    assert client.get("/trucks/NOPE0000").status_code == 404


def test_hub_id_filter_on_trucks_alerts_and_kpis(client):
    pune = next(h["id"] for h in client.get("/hubs").json() if h["name"] == "Pune")
    trucks = client.get(f"/trucks?hub_id={pune}").json()
    assert 0 < len(trucks) < 25
    assert MH in {t["truck_no"] for t in trucks}
    assert all(
        "Pune" in (t["hub_name"], t["origin_hub_name"], t["destination_hub_name"]) for t in trucks
    )
    assert client.get(f"/kpis?hub_id={pune}").json()["total_trucks"] == len(trucks)
    alerts = {a["truck_no"] for a in client.get(f"/alerts?hub_id={pune}").json()}
    assert MH in alerts and KA01 not in alerts


def test_kpis_at_seed_time(client):
    k = client.get("/kpis").json()
    assert (k["total_trucks"], k["in_transit"], k["at_hub"], k["in_workshop"], k["stopped"]) == (
        25,
        13,
        10,
        1,
        1,
    )
    assert (
        k["idle_trucks"],
        k["open_alerts"],
        k["acknowledged_alerts"],
        k["escalated_alerts"],
    ) == (2, 5, 0, 0)
    assert k["reason_pending"] == 2 and isinstance(k["avg_minutes_at_hub"], int)
    assert set(k["delay_reason_counts"]) == {
        "waiting_load", "no_driver", "docks_full", "leaving_now", "ready", "no_reply"
    }  # fmt: skip
    assert k["as_of"].endswith("Z")


def test_on_time_departure_pct_is_a_real_number(client):
    k = client.get("/kpis").json()
    assert isinstance(k["on_time_departure_pct"], int) and 0 <= k["on_time_departure_pct"] <= 100
    with Session(engine) as s:
        departures = [e for e in s.exec(select(Event)) if e.type == EventType.DEPARTED]
    grace = timedelta(minutes=settings.on_time_grace_min)
    on_time = sum(1 for e in departures if e.occurred_at <= e.planned_departure + grace)
    assert 13 <= len(departures) <= 16
    assert all(clock.now() - e.occurred_at < timedelta(hours=24) for e in departures)
    assert k["on_time_departure_pct"] == round(on_time * 100 / len(departures))
    assert 0 < len(departures) - on_time  # some left late


def test_alerts_endpoint_and_filters(client):
    assert len(client.get("/alerts").json()) == 5
    assert len(client.get("/alerts?status=open").json()) == 5
    assert client.get("/alerts?status=resolved").json() == []
    assert client.get("/alerts?status=bogus").status_code == 422


def _digest() -> tuple:
    """Every non-time column of every table, for comparing two seeds."""
    tables = ("hubs", "drivers", "trucks", "consignments", "pings", "events", "alerts", "messages")
    with closing(sqlite3.connect(engine.url.database)) as c:
        out = []
        for t in tables:
            cols = [r[1] for r in c.execute(f"pragma table_info({t})") if r[2] != "DATETIME"]
            out.append(c.execute(f"select {','.join(cols)} from {t} order by 1,2").fetchall())
        return tuple(map(repr, out)), c.execute("pragma foreign_key_check").fetchall()


def test_seed_is_deterministic_rerunnable_and_has_no_foreign_key_errors():
    reseed()
    first, fk_errors = _digest()
    reseed()
    second, _ = _digest()
    assert first == second
    assert fk_errors == []


def test_demo_phone_replaces_every_hub_manager_phone(monkeypatch):
    monkeypatch.setattr(settings, "demo_phone", "+919999999999")
    reseed()
    with Session(engine) as s:
        assert {h.manager_phone for h in s.exec(select(Hub))} == {"+919999999999"}


@pytest.mark.parametrize("path", ["/trucks/KA01JK7788", "/hubs"])
def test_responses_have_snake_case_keys(client, path):
    body = client.get(path).json()
    keys = body.keys() if isinstance(body, dict) else body[0].keys()
    assert all(k == k.lower() and " " not in k for k in keys)
