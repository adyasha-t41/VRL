import pytest
from sqlmodel import Session

from app import clock
from app.database import engine
from app.models import Alert, Truck
from app.models.enums import AlertStatus, DelayReason, TruckStatus
from app.services.alert_actions import AlertNotFound, AlertResolved, acknowledge
from tests.helpers import (
    HELD,
    KA01,
    KA25,
    MH,
    STOPPED,
    advance,
    alert_ids,
    get_alert,
    refresh_pings,
    run_rules,
    update,
)


def _ack(client, alert_id: int, **body):
    return client.post(f"/alerts/{alert_id}/ack", json=body or None)


def _held_id() -> int:
    return alert_ids()[(MH, HELD)]


# ---- acknowledging --------------------------------------------------------


def test_ack_marks_the_alert_acknowledged_and_shows_in_alerts_and_kpis(client):
    before = client.get("/kpis").json()
    response = _ack(client, _held_id())
    assert response.status_code == 200
    alert = response.json()
    assert alert["status"] == "acknowledged"
    assert alert["acknowledged_at"] is not None
    assert (alert["owner_role"], alert["is_escalated"], alert["escalation_level"]) == (
        "hub_manager",
        False,
        0,
    )
    listed = {a["id"]: a for a in client.get("/alerts").json()}
    assert listed[alert["id"]]["status"] == "acknowledged"
    after = client.get("/kpis").json()
    assert (before["acknowledged_alerts"], after["acknowledged_alerts"]) == (0, 1)
    assert after["open_alerts"] == before["open_alerts"]  # still unresolved


def test_ack_response_has_the_same_shape_as_get_alerts(client):
    alert_id = _held_id()
    response = _ack(client, alert_id).json()
    listed = next(a for a in client.get("/alerts").json() if a["id"] == alert_id)
    assert response == listed


def test_acknowledging_twice_keeps_the_first_acknowledged_at(client):
    alert_id = _held_id()
    first = _ack(client, alert_id).json()
    advance(minutes=10)
    second = _ack(client, alert_id)
    assert second.status_code == 200
    second = second.json()
    assert second["acknowledged_at"] == first["acknowledged_at"]
    # Only the computed age moves with the clock; every stored field is unchanged.
    assert second | {"age_minutes": 0} == first | {"age_minutes": 0}
    assert (first["age_minutes"], second["age_minutes"]) == (0, 10)


@pytest.mark.parametrize("body", [None, {}, {"reason": None}])
def test_ack_accepts_no_body_empty_body_or_null_reason(client, body):
    response = client.post(f"/alerts/{_held_id()}/ack", json=body)
    assert response.status_code == 200
    assert response.json()["reason"] is None


# ---- reasons --------------------------------------------------------------


def test_a_reason_is_saved_and_a_second_reason_replaces_it(client):
    alert_id = _held_id()
    first = _ack(client, alert_id, reason="waiting_load").json()
    assert first["reason"] == "waiting_load"
    second = _ack(client, alert_id, reason="docks_full").json()
    assert second["reason"] == "docks_full"
    assert second["acknowledged_at"] == first["acknowledged_at"]
    assert second["status"] == "acknowledged"


def test_a_reason_sent_on_the_second_ack_is_recorded(client):
    alert_id = _held_id()
    _ack(client, alert_id)
    second = _ack(client, alert_id, reason="no_driver").json()
    assert second["reason"] == "no_driver"


def test_a_reason_replaces_no_reply_and_the_level_stays(client):
    alert_id = _held_id()
    update(Alert, alert_id, last_notified_at=clock.now())
    advance(minutes=31)
    refresh_pings()
    run_rules()
    escalated = get_alert(alert_id)
    assert (escalated.reason, escalated.escalation_level) == (DelayReason.NO_REPLY, 1)
    response = _ack(client, alert_id, reason="docks_full").json()
    assert (response["reason"], response["escalation_level"]) == ("docks_full", 1)


def test_acknowledging_with_no_reply_is_accepted_and_stops_the_no_reply_escalation(client):
    """Known behaviour: no_reply is a normal reason; ack sets acknowledged_at, so the
    30-minute no-reply rule no longer escalates the alert."""
    alert_id = _held_id()
    response = _ack(client, alert_id, reason="no_reply")
    assert response.status_code == 200
    assert response.json()["reason"] == "no_reply"
    assert response.json()["acknowledged_at"] is not None
    update(Alert, alert_id, last_notified_at=clock.now())
    advance(minutes=31)
    refresh_pings()
    run_rules()
    assert get_alert(alert_id).escalation_level == 0


# ---- errors ---------------------------------------------------------------


def test_unknown_alert_is_404(client):
    response = _ack(client, 999999)
    assert response.status_code == 404
    assert response.json()["detail"] == "alert not found"


def test_resolved_alert_is_409_and_a_reason_is_not_recorded(client):
    alert_id = alert_ids()[(KA01, STOPPED)]
    update(Truck, KA01, status=TruckStatus.IN_TRANSIT)
    run_rules()
    response = _ack(client, alert_id, reason="docks_full")
    assert response.status_code == 409
    assert response.json()["detail"] == "alert is already resolved"
    assert get_alert(alert_id).reason is None


def test_invalid_reason_is_422(client):
    assert _ack(client, _held_id(), reason="bogus").status_code == 422


# ---- escalation is untouched ----------------------------------------------


def test_ack_never_changes_the_level_or_resolves_the_alert(client):
    hub_id, road_id = _held_id(), alert_ids()[(KA01, STOPPED)]
    _ack(client, hub_id)
    _ack(client, road_id, reason="docks_full")
    hub, road = get_alert(hub_id), get_alert(road_id)
    assert (hub.escalation_level, hub.status, hub.resolved_at) == (
        0,
        AlertStatus.ACKNOWLEDGED,
        None,
    )
    assert (road.escalation_level, road.status, road.resolved_at) == (
        1,
        AlertStatus.ACKNOWLEDGED,
        None,
    )


def test_an_acknowledged_hub_alert_is_not_no_reply_escalated_but_the_timers_still_run(client):
    alert_id = _held_id()
    update(Alert, alert_id, last_notified_at=clock.now())
    _ack(client, alert_id)
    advance(minutes=31)
    refresh_pings()
    run_rules()
    alert = get_alert(alert_id)
    assert (alert.escalation_level, alert.reason) == (0, None)
    advance(hours=1, minutes=31)  # 2h02 since the alert was created
    refresh_pings()
    run_rules()
    assert get_alert(alert_id).escalation_level == 1


# ---- the service function (what the WhatsApp bot will call) ----------------


def test_service_acknowledge_returns_the_alert_and_records_the_reason():
    alert_id = _held_id()
    with Session(engine) as session:
        alert = acknowledge(session, alert_id, DelayReason.DOCKS_FULL)
        assert alert.status == AlertStatus.ACKNOWLEDGED
        assert alert.reason == DelayReason.DOCKS_FULL
        first_time = alert.acknowledged_at
        again = acknowledge(session, alert_id)
        assert again.acknowledged_at == first_time
        assert again.reason == DelayReason.DOCKS_FULL  # no reason given: unchanged


def test_service_raises_for_unknown_and_resolved_alerts():
    with Session(engine) as session:
        with pytest.raises(AlertNotFound):
            acknowledge(session, 999999)
    stopped_id = alert_ids()[(KA01, STOPPED)]
    update(Truck, KA01, status=TruckStatus.IN_TRANSIT)
    run_rules()
    with Session(engine) as session:
        with pytest.raises(AlertResolved):
            acknowledge(session, stopped_id)


def test_ack_of_a_different_truck_does_not_touch_other_alerts(client):
    ids = alert_ids()
    _ack(client, ids[(KA25, HELD)])
    assert get_alert(ids[(MH, HELD)]).status == AlertStatus.OPEN
