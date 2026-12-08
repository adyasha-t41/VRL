import xml.etree.ElementTree as ET

from sqlmodel import Session, select

from app.config import settings
from app.database import engine
from app.models import Message
from app.models.enums import AlertStatus, DelayReason, MessageDirection, MessageStatus
from tests.helpers import DELAYED, HELD, KA25, MH, alert_ids, get_alert, hub_phone, messages_for
from tests.twilio_helpers import WEBHOOK, FakeTwilioClient, notify_with, sign


def _post(client, form: dict[str, str], signed: bool = True, **headers: str):
    """POST a Twilio-style form, signed with the right token unless told otherwise."""
    if signed:
        headers["X-Twilio-Signature"] = sign(form)
    return client.post(WEBHOOK, data=form, headers=headers)


def _form(phone: str, body: str, sid: str = "SMin1", **extra: str) -> dict[str, str]:
    return {"From": f"whatsapp:{phone}", "Body": body, "MessageSid": sid, **extra}


def _text(response) -> str:
    """The text inside the TwiML <Message>."""
    return ET.fromstring(response.text).findtext("Message")


def _sid_of(alert_id: int) -> str:
    return messages_for(alert_id=alert_id)[0].provider_sid


# ---- accepted and rejected --------------------------------------------------


def test_a_signed_message_is_processed_and_answered_in_twiml(client, twilio_mode):
    notify_with(FakeTwilioClient())
    alert_id = alert_ids()[(MH, HELD)]
    response = _post(client, _form(hub_phone("Pune"), "2"))
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/xml")
    assert "No driver" in _text(response)
    alert = get_alert(alert_id)
    assert (alert.status, alert.reason) == (AlertStatus.ACKNOWLEDGED, DelayReason.NO_DRIVER)


def test_a_bad_or_missing_signature_is_rejected_and_changes_nothing(client, twilio_mode):
    notify_with(FakeTwilioClient())
    before = len(messages_for())
    form = _form(hub_phone("Pune"), "2")
    wrong = client.post(WEBHOOK, data=form, headers={"X-Twilio-Signature": "bad"})
    missing = client.post(WEBHOOK, data=form)
    tampered = client.post(
        WEBHOOK, data={**form, "Body": "3"}, headers={"X-Twilio-Signature": sign(form)}
    )
    assert [wrong.status_code, missing.status_code, tampered.status_code] == [403, 403, 403]
    assert len(messages_for()) == before
    assert get_alert(alert_ids()[(MH, HELD)]).status == AlertStatus.OPEN


def test_a_signature_made_for_another_url_is_rejected(client, twilio_mode):
    notify_with(FakeTwilioClient())
    form = _form(hub_phone("Pune"), "2")
    other = sign(form, url="https://other.example.com" + WEBHOOK)
    response = client.post(WEBHOOK, data=form, headers={"X-Twilio-Signature": other})
    assert response.status_code == 403


def test_signature_checking_can_be_switched_off(client, twilio_mode, monkeypatch):
    notify_with(FakeTwilioClient())
    monkeypatch.setattr(settings, "twilio_validate_signature", False)
    assert _post(client, _form(hub_phone("Pune"), "2"), signed=False).status_code == 200


def test_a_form_without_from_or_sid_is_a_400(client, twilio_mode):
    assert _post(client, {"Body": "2", "MessageSid": "SMx"}).status_code == 400
    assert _post(client, {"From": "whatsapp:+910000000001", "Body": "2"}).status_code == 400


def test_the_webhook_is_404_in_mock_mode_and_mock_incoming_is_404_in_twilio_mode(
    client, monkeypatch
):
    assert _post(client, _form("+910000000001", "2")).status_code == 404
    monkeypatch.setattr(settings, "whatsapp_mode", "twilio")
    body = {"from_phone": "+910000000001", "body": "2"}
    assert client.post("/whatsapp/mock/incoming", json=body).status_code == 404


# ---- parsing and phone numbers ---------------------------------------------


def test_the_form_is_decoded_the_prefix_stripped_and_rows_logged(client, twilio_mode):
    notify_with(FakeTwilioClient())
    phone = hub_phone("Pune")
    _post(client, _form(phone, "no driver", sid="SMabc"))  # '+' and spaces survive form encoding
    rows = [m for m in messages_for(phone=phone) if m.direction == MessageDirection.INBOUND]
    [inbound] = rows
    assert (inbound.phone, inbound.body, inbound.provider_sid) == (phone, "no driver", "SMabc")
    assert inbound.status == MessageStatus.RECEIVED
    reply = [m for m in messages_for(phone=phone) if m.status == MessageStatus.REPLY]
    assert len(reply) == 1 and reply[0].provider_sid == "SMabc"
    assert get_alert(alert_ids()[(MH, HELD)]).reason == DelayReason.NO_DRIVER


def test_xml_in_a_reply_is_escaped(client, twilio_mode):
    response = _post(client, _form("+919999999999", "<b>&</b>"))
    assert response.status_code == 200
    assert ET.fromstring(response.text).findtext("Message")  # parses, so it was escaped


# ---- quoted replies ---------------------------------------------------------


def _hubballi_setup():
    notify_with(FakeTwilioClient())
    ids = alert_ids()
    return hub_phone("Hubballi"), ids[(KA25, HELD)], ids[(KA25, DELAYED)]


def test_without_a_quote_two_open_alerts_are_ambiguous(client, twilio_mode):
    phone, held, delayed = _hubballi_setup()
    response = _post(client, _form(phone, "2"))
    assert str(held) in _text(response) and str(delayed) in _text(response)
    assert get_alert(held).status == get_alert(delayed).status == AlertStatus.OPEN


def test_a_quoted_message_picks_the_alert(client, twilio_mode):
    phone, held, delayed = _hubballi_setup()
    form = _form(phone, "2", OriginalRepliedMessageSid=_sid_of(delayed))
    _post(client, form)
    assert get_alert(delayed).reason == DelayReason.NO_DRIVER
    assert get_alert(held).status == AlertStatus.OPEN


def test_an_id_typed_in_the_text_beats_the_quoted_message(client, twilio_mode):
    phone, held, delayed = _hubballi_setup()
    form = _form(phone, f"{held} 2", OriginalRepliedMessageSid=_sid_of(delayed))
    _post(client, form)
    assert get_alert(held).reason == DelayReason.NO_DRIVER
    assert get_alert(delayed).status == AlertStatus.OPEN


def test_quoting_a_message_sent_to_someone_else_is_refused(client, twilio_mode):
    phone, held, delayed = _hubballi_setup()
    pune = hub_phone("Pune")
    form = _form(pune, "2", OriginalRepliedMessageSid=_sid_of(held))
    response = _post(client, form)
    assert "isn't assigned to this number" in _text(response)
    assert get_alert(held).status == AlertStatus.OPEN
    assert get_alert(alert_ids()[(MH, HELD)]).status == AlertStatus.OPEN


def test_an_unknown_quoted_sid_falls_back_to_normal_matching(client, twilio_mode):
    notify_with(FakeTwilioClient())
    form = _form(hub_phone("Pune"), "2", OriginalRepliedMessageSid="SMunknown")
    _post(client, form)
    assert get_alert(alert_ids()[(MH, HELD)]).reason == DelayReason.NO_DRIVER


# ---- webhook retries --------------------------------------------------------


def test_a_repeated_message_sid_returns_the_earlier_reply_and_acts_once(client, twilio_mode):
    notify_with(FakeTwilioClient())
    form = _form(hub_phone("Pune"), "2", sid="SMretry")
    first = _post(client, form)
    stamp = get_alert(alert_ids()[(MH, HELD)]).acknowledged_at
    rows = len(messages_for())
    second = _post(client, form)
    assert _text(second) == _text(first)
    assert len(messages_for()) == rows  # nothing logged twice
    assert get_alert(alert_ids()[(MH, HELD)]).acknowledged_at == stamp
    with Session(engine) as session:
        inbound = session.exec(
            select(Message).where(Message.provider_sid == "SMretry", Message.status == "received")
        ).all()
    assert len(inbound) == 1


def test_a_failed_message_does_not_count_as_sent_to_that_person(client, twilio_mode):
    notify_with(FakeTwilioClient(fail_on={1}))  # the Pune alert fails and is never delivered
    response = _post(client, _form(hub_phone("Pune"), "2"))
    assert "no open alert" in _text(response).lower()
    assert get_alert(alert_ids()[(MH, HELD)]).status == AlertStatus.OPEN
