from datetime import timedelta, timezone

from sqlmodel import Session

from app import clock
from app.database import engine
from app.models import Hub, Truck
from app.sim import seed_data as data

MOVER = data.MOVING_TRUCKS[0]


def _dest() -> Hub:
    with Session(engine) as session:
        return session.get(Hub, session.get(Truck, MOVER).destination_hub_id)


def _body(minutes: float, lat: float, lng: float, **extra) -> dict:
    ts = (clock.now() + timedelta(hours=1, minutes=minutes)).replace(microsecond=0)
    return {"truck_no": MOVER, "latitude": lat, "longitude": lng, "ts": ts.isoformat(), **extra}


def test_a_ping_is_stored_and_the_truck_state_returned(client):
    dest = _dest()
    response = client.post(
        "/pings", json=_body(0, dest.latitude + 0.05, dest.longitude, speed_kmph=48)
    )
    assert response.status_code == 200
    assert response.json() == {
        "stored": True,
        "status": "in_transit",
        "current_hub_id": None,
        "events": [],
    }
    truck = client.get(f"/trucks/{MOVER}").json()
    assert truck["last_lat"] == dest.latitude + 0.05


def test_an_arrival_is_reported_and_visible_in_the_truck_list(client):
    dest = _dest()
    for minute in (0, 5):
        client.post("/pings", json=_body(minute, dest.latitude, dest.longitude, speed_kmph=0))
    last = client.post("/pings", json=_body(10, dest.latitude, dest.longitude, speed_kmph=0)).json()
    assert last["events"] == ["arrived"]
    assert (last["status"], last["current_hub_id"]) == ("at_hub", dest.id)
    row = next(t for t in client.get("/trucks").json() if t["truck_no"] == MOVER)
    assert (row["status"], row["hub_name"], row["is_loaded"]) == ("at_hub", dest.name, False)


def test_the_same_ping_twice_is_stored_once(client):
    dest = _dest()
    body = _body(0, dest.latitude + 0.05, dest.longitude)
    assert client.post("/pings", json=body).json()["stored"] is True
    assert client.post("/pings", json=body).json()["stored"] is False


def test_an_unknown_truck_is_404(client):
    body = _body(0, 12.0, 77.0) | {"truck_no": "XX00XX0000"}
    assert client.post("/pings", json=body).status_code == 404


def test_a_time_without_a_timezone_is_422(client):
    body = _body(0, 12.0, 77.0) | {"ts": "2030-01-01T10:00:00"}
    assert client.post("/pings", json=body).status_code == 422


def test_a_time_with_any_timezone_is_accepted_and_stored_as_that_instant(client):
    dest = _dest()
    ist = timezone(timedelta(hours=5, minutes=30))
    ts = (clock.now() + timedelta(hours=2)).astimezone(ist).replace(microsecond=0)
    body = _body(0, dest.latitude + 0.05, dest.longitude) | {"ts": ts.isoformat()}
    assert client.post("/pings", json=body).status_code == 200
    with Session(engine) as session:
        assert session.get(Truck, MOVER).last_ping_at == ts


def test_bad_values_are_422(client):
    for change in (
        {"latitude": 91},
        {"latitude": -91},
        {"longitude": 181},
        {"speed_kmph": -1},
        {"ts": "not a time"},
    ):
        assert client.post("/pings", json=_body(0, 12.0, 77.0) | change).status_code == 422
    assert client.post("/pings", json={"truck_no": MOVER}).status_code == 422
