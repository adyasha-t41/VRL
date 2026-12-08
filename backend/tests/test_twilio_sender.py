import logging

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.config import settings
from app.database import engine
from app.main import app
from app.models import Alert, Message
from app.models.enums import MessageStatus
from app.services.sender import (
    MockSender,
    TwilioSender,
    get_sender,
    plain_phone,
    validate_twilio_config,
    whatsapp_address,
)
from app.services.sender import make_client as real_make_client
from app.sim import run_rules
from tests.helpers import HELD, MH, alert_ids, get_alert, hub_phone, messages_for, reseed
from tests.twilio_helpers import FROM, TOKEN, FakeTwilioClient, notify_with, sender_for

# ---- phone handling ---------------------------------------------------------


def test_phone_numbers_are_normalised_both_ways():
    assert whatsapp_address("+919876543210") == "whatsapp:+919876543210"
    assert whatsapp_address("whatsapp:+919876543210") == "whatsapp:+919876543210"
    assert plain_phone("whatsapp:+919876543210") == "+919876543210"
    assert plain_phone("whatsapp:+91 98765 43210") == "+919876543210"
    assert plain_phone("whatsapp:919876543210") == "+919876543210"  # a '+' lost in transit
    assert plain_phone(" +919876543210 ") == "+919876543210"


# ---- the sender -------------------------------------------------------------


def test_send_uses_whatsapp_addresses_and_returns_the_sid():
    client = FakeTwilioClient()
    result = sender_for(client).send("+919876543210", "hello")
    assert client.calls == [{"from_": FROM, "to": "whatsapp:+919876543210", "body": "hello"}]
    assert (result.status, result.provider_sid) == (MessageStatus.SENT, f"SM{1:032d}")


def test_the_from_number_works_with_or_without_the_prefix():
    client = FakeTwilioClient()
    TwilioSender(client, "+14155238886").send("+919876543210", "hi")
    assert client.calls[0]["from_"] == FROM


def test_a_failed_send_is_returned_not_raised_and_logs_no_secrets(caplog):
    client = FakeTwilioClient(fail_all=True)
    with caplog.at_level(logging.INFO):
        result = sender_for(client).send("+919876543210", "hello")
    assert (result.status, result.provider_sid) == (MessageStatus.FAILED, None)
    assert "63016" in caplog.text and "TwilioRestException" in caplog.text
    assert TOKEN not in caplog.text


def test_any_unexpected_error_also_becomes_failed():
    class Broken:
        messages = None

    result = TwilioSender(Broken(), FROM).send("+919876543210", "hello")
    assert result.status == MessageStatus.FAILED


# ---- the notifier with twilio ----------------------------------------------


def test_notifier_stores_plain_numbers_and_the_twilio_sid(twilio_mode):
    client = FakeTwilioClient()
    result = notify_with(client)
    assert (result.sent, result.failed, result.not_attempted) == (5, 0, 0)
    pune = messages_for(alert_id=alert_ids()[(MH, HELD)])[0]
    assert (pune.phone, pune.status) == (hub_phone("Pune"), MessageStatus.SENT)
    assert not pune.phone.startswith("whatsapp:")
    assert pune.provider_sid and pune.provider_sid.startswith("SM")
    assert {c["to"] for c in client.calls} >= {"whatsapp:" + hub_phone("Pune")}


def test_the_row_and_notified_level_are_committed_before_the_network_call(twilio_mode):
    seen = []

    def look() -> None:
        with Session(engine) as session:
            rows = session.exec(select(Message)).all()
            alerts = session.exec(select(Alert)).all()
            seen.append(
                (
                    [m.status for m in rows],
                    [a.notified_level for a in alerts if a.notified_level is not None],
                )
            )

    client = FakeTwilioClient()
    client.on_call = look
    notify_with(client)
    statuses, levels = seen[0]  # state as the very first send began
    assert statuses == [MessageStatus.QUEUED]
    assert levels == [0]


def test_a_failed_send_is_recorded_and_stops_the_run(twilio_mode):
    client = FakeTwilioClient(fail_on={1})
    result = notify_with(client)
    assert (result.sent, result.failed, result.not_attempted) == (0, 1, 4)
    assert len(client.calls) == 1  # nothing after the failure was attempted
    [failed] = messages_for()
    assert (failed.status, failed.provider_sid) == (MessageStatus.FAILED, None)
    first = get_alert(failed.alert_id)
    assert first.notified_level == 0  # marked as notified, so it is not re-sent by itself


def test_the_next_run_sends_the_untouched_alerts_but_never_retries_the_failed_one(twilio_mode):
    client = FakeTwilioClient(fail_on={1})
    notify_with(client)
    failed_alert = messages_for()[0].alert_id
    again = notify_with(client)
    assert (again.sent, again.failed) == (4, 0)
    assert len(client.calls) == 5
    assert [m.status for m in messages_for(alert_id=failed_alert)] == [MessageStatus.FAILED]
    third = notify_with(client)
    assert (third.sent, len(client.calls)) == (0, 5)


# ---- startup check and sender choice ---------------------------------------


def test_twilio_mode_without_credentials_fails_with_the_variable_names(monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_mode", "twilio")
    monkeypatch.setattr(settings, "twilio_inbound", "webhook")
    monkeypatch.setattr(settings, "twilio_account_sid", "")
    monkeypatch.setattr(settings, "twilio_auth_token", "")
    monkeypatch.setattr(settings, "twilio_whatsapp_from", FROM)
    monkeypatch.setattr(settings, "public_base_url", "")
    with pytest.raises(RuntimeError) as error:
        validate_twilio_config()
    text = str(error.value)
    for name in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "PUBLIC_BASE_URL"):
        assert name in text
    assert "TWILIO_WHATSAPP_FROM" not in text and FROM not in text
    with pytest.raises(RuntimeError, match="TWILIO_AUTH_TOKEN"):
        real_make_client()  # the guard fixture replaces make_client; this is the real one
    with pytest.raises(RuntimeError), TestClient(app):
        pass  # the app itself refuses to start


def test_public_base_url_is_not_needed_when_signature_checking_is_off(twilio_mode, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "")
    monkeypatch.setattr(settings, "twilio_validate_signature", False)
    validate_twilio_config()
    monkeypatch.setattr(settings, "twilio_validate_signature", True)
    with pytest.raises(RuntimeError, match="PUBLIC_BASE_URL"):
        validate_twilio_config()


def test_the_sender_follows_the_mode(twilio_mode, monkeypatch):
    assert isinstance(get_sender(), TwilioSender)
    monkeypatch.setattr(settings, "whatsapp_mode", "mock")
    assert isinstance(get_sender(), MockSender)


def test_mock_mode_starts_without_any_twilio_settings(monkeypatch):
    monkeypatch.setattr(settings, "twilio_auth_token", "")
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


# ---- nothing sends by accident ---------------------------------------------


def test_seeding_and_run_rules_never_send_in_twilio_mode(twilio_mode):
    reseed(notify_now=True)
    assert messages_for() == []
    run_rules.main()
    assert messages_for() == []
