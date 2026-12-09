from app.config import settings
from tests.helpers import HELD, MH, alert_ids, get_alert, hub_phone, run_notify


def test_messages_are_listed_oldest_first_with_all_fields(client):
    run_notify()
    messages = client.get("/messages").json()
    assert len(messages) == 5
    assert [m["id"] for m in messages] == sorted(m["id"] for m in messages)
    first = messages[0]
    assert set(first) == {
        "id", "created_at", "direction", "phone", "role",
        "alert_id", "body", "status", "provider_sid",
    }  # fmt: skip
    assert (first["direction"], first["status"], first["provider_sid"]) == (
        "outbound",
        "mock",
        None,
    )
    assert first["created_at"].endswith("Z")


def test_messages_can_be_filtered_by_alert_and_by_phone(client):
    run_notify()
    alert_id = alert_ids()[(MH, HELD)]
    by_alert = client.get(f"/messages?alert_id={alert_id}").json()
    assert [m["alert_id"] for m in by_alert] == [alert_id]
    pune = hub_phone("Pune")
    assert len(client.get("/messages", params={"phone": pune}).json()) == 1
    assert (
        len(client.get(f"/messages?phone={pune}").json()) == 1
    )  # a raw '+' becomes a space in URLs
    assert client.get("/messages?phone=%2B910000000099").json() == []
    assert client.get("/messages?alert_id=abc").status_code == 422


def test_mock_incoming_runs_the_same_handler_and_returns_the_reply(client):
    run_notify()
    alert_id = alert_ids()[(MH, HELD)]
    response = client.post(
        "/whatsapp/mock/incoming", json={"from_phone": hub_phone("Pune"), "body": "3"}
    )
    assert response.status_code == 200
    assert response.json() == {
        "reply": f"Thanks. Alert #{alert_id} (MH12AB1234) acknowledged, reason Docks full."
    }
    assert get_alert(alert_id).reason.value == "docks_full"
    log = client.get(f"/messages?alert_id={alert_id}").json()
    assert [m["direction"] for m in log] == ["outbound", "inbound", "outbound"]


def test_mock_incoming_accepts_a_phone_without_the_plus(client):
    run_notify()
    phone = hub_phone("Pune").lstrip("+")
    reply = client.post("/whatsapp/mock/incoming", json={"from_phone": phone, "body": "2"}).json()
    assert "acknowledged" in reply["reply"]


def test_mock_incoming_validates_its_body(client):
    assert client.post("/whatsapp/mock/incoming", json={"body": "2"}).status_code == 422
    assert client.post("/whatsapp/mock/incoming", json={}).status_code == 422


def test_mock_incoming_is_404_outside_mock_mode_but_the_log_stays_readable(client, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_mode", "twilio")
    response = client.post("/whatsapp/mock/incoming", json={"from_phone": "+91", "body": "2"})
    assert response.status_code == 404
    assert client.get("/messages").status_code == 200


def test_ack_endpoint_and_the_bot_share_one_code_path(client):
    run_notify()
    alert_id = alert_ids()[(MH, HELD)]
    api = client.post(f"/alerts/{alert_id}/ack", json={"reason": "no_driver"}).json()
    assert api["reason"] == "no_driver" and api["status"] == "acknowledged"
    bot = client.post(
        "/whatsapp/mock/incoming", json={"from_phone": hub_phone("Pune"), "body": "3"}
    ).json()
    assert "Docks full" in bot["reply"]
    assert get_alert(alert_id).acknowledged_at is not None
    assert client.get("/kpis").json()["acknowledged_alerts"] == 1


def test_config_reports_only_the_whatsapp_mode(client, monkeypatch):
    assert client.get("/config").json() == {"whatsapp_mode": "mock"}
    monkeypatch.setattr(settings, "whatsapp_mode", "twilio")
    assert client.get("/config").json() == {"whatsapp_mode": "twilio"}
