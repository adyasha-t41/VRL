import pytest
from sqlmodel import Session

from app import clock
from app.config import settings
from app.database import engine
from app.models import Alert, Truck
from app.models.enums import AlertStatus, DelayReason, MessageDirection, MessageStatus, TruckStatus
from app.services import templates
from app.services.inbound import Parsed, parse
from tests.helpers import (
    DELAYED,
    HELD,
    KA01,
    KA22,
    KA25,
    MH,
    READY,
    STOPPED,
    advance,
    alert_ids,
    get_alert,
    hub_phone,
    messages_for,
    refresh_pings,
    reply,
    reseed,
    run_notify,
    run_rules,
    update,
)

FLEET = "+911111111111"


@pytest.fixture(autouse=True)
def notified(fresh_db):
    """Every test here starts after the first notifications went out."""
    run_notify()


# ---- parsing --------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1", Parsed(None, reason=DelayReason.WAITING_LOAD)),
        ("2", Parsed(None, reason=DelayReason.NO_DRIVER)),
        ("3", Parsed(None, reason=DelayReason.DOCKS_FULL)),
        ("4", Parsed(None, reason=DelayReason.LEAVING_NOW)),
        ("5", Parsed(None, reason=DelayReason.READY)),
        ("  No Driver  ", Parsed(None, reason=DelayReason.NO_DRIVER)),
        ("waiting for load", Parsed(None, reason=DelayReason.WAITING_LOAD)),
        ("Docks full", Parsed(None, reason=DelayReason.DOCKS_FULL)),
        ("leaving now", Parsed(None, reason=DelayReason.LEAVING_NOW)),
        ("ready", Parsed(None, reason=DelayReason.READY)),
        ("12 2", Parsed(12, reason=DelayReason.NO_DRIVER)),
        ("#12 docks full", Parsed(12, reason=DelayReason.DOCKS_FULL)),
        ("7 Ready!", Parsed(7, reason=DelayReason.READY)),
        ("ok", Parsed(None, ack=True)),
        ("ACK", Parsed(None, ack=True)),
        ("12 ok", Parsed(12, ack=True)),
        ("ok 12", Parsed(12, ack=True)),
        ("6", Parsed()),
        ("12", Parsed()),
        ("hello", Parsed()),
        ("", Parsed()),
    ],
)
def test_parse_every_form(text, expected):
    assert parse(text) == expected


# ---- answering ------------------------------------------------------------


def test_a_plain_number_answers_the_one_waiting_alert_and_records_the_reason():
    ids = alert_ids()
    advance(minutes=5)
    text = reply(hub_phone("Pune"), "2")
    alert = get_alert(ids[(MH, HELD)])
    assert (alert.status, alert.reason) == (AlertStatus.ACKNOWLEDGED, DelayReason.NO_DRIVER)
    assert alert.acknowledged_at is not None  # set by alert_actions.acknowledge
    assert alert.escalation_level == 0
    assert text == f"Thanks. Alert #{alert.id} (MH12AB1234) acknowledged, reason No driver."


def test_option_words_work_too():
    ids = alert_ids()
    reply(hub_phone("Bengaluru"), "ready")
    assert get_alert(ids[(KA22, READY)]).reason == DelayReason.READY


def test_alert_id_then_choice_in_every_form():
    ids = alert_ids()
    reply(hub_phone("Pune"), f"{ids[(MH, HELD)]} 3")
    assert get_alert(ids[(MH, HELD)]).reason == DelayReason.DOCKS_FULL
    reply(hub_phone("Pune"), f"#{ids[(MH, HELD)]} leaving now")
    assert get_alert(ids[(MH, HELD)]).reason == DelayReason.LEAVING_NOW


def test_a_second_answer_replaces_the_first_via_the_latest_message():
    ids = alert_ids()
    reply(hub_phone("Pune"), "2")
    reply(hub_phone("Pune"), "3")  # nothing waiting; falls back to the latest alert
    alert = get_alert(ids[(MH, HELD)])
    assert alert.reason == DelayReason.DOCKS_FULL and alert.status == AlertStatus.ACKNOWLEDGED


def test_ok_acknowledges_a_fleet_manager_alert_without_a_reason():
    ids = alert_ids()
    reply(FLEET, "ok")
    alert = get_alert(ids[(KA01, STOPPED)])
    assert (alert.status, alert.reason, alert.escalation_level) == (
        AlertStatus.ACKNOWLEDGED,
        None,
        1,
    )


@pytest.mark.parametrize("text", ["ack", "OK", "okay", "ok {id}", "{id} ok"])
def test_ack_word_variants(text):
    ids = alert_ids()
    reply(FLEET, text.format(id=ids[(KA01, STOPPED)]))
    assert get_alert(ids[(KA01, STOPPED)]).status == AlertStatus.ACKNOWLEDGED


def test_a_hub_manager_saying_ok_is_asked_for_a_reason():
    ids = alert_ids()
    text = reply(hub_phone("Pune"), "ok")
    assert text.startswith(f"Please give a reason for alert #{ids[(MH, HELD)]}.")
    assert get_alert(ids[(MH, HELD)]).status == AlertStatus.OPEN


def test_a_reply_stops_the_no_reply_escalation():
    ids = alert_ids()
    reply(hub_phone("Pune"), "2")
    advance(minutes=31)
    refresh_pings()
    run_rules()
    assert get_alert(ids[(MH, HELD)]).escalation_level == 0


# ---- which alert a reply belongs to ---------------------------------------


def test_two_waiting_alerts_are_not_guessed_the_bot_lists_them():
    ids = alert_ids()
    held, delayed = ids[(KA25, HELD)], ids[(KA25, DELAYED)]
    text = reply(hub_phone("Hubballi"), "2")
    assert text == templates.ambiguity_text(sorted([held, delayed]))
    assert f"#{held}" in text and f"#{delayed}" in text and "e.g." in text
    assert (
        get_alert(held).status == AlertStatus.OPEN and get_alert(delayed).status == AlertStatus.OPEN
    )
    reply(hub_phone("Hubballi"), f"{delayed} 2")
    assert get_alert(delayed).reason == DelayReason.NO_DRIVER
    reply(hub_phone("Hubballi"), "3")  # only one waiting now, so a plain number works
    assert get_alert(held).reason == DelayReason.DOCKS_FULL


def test_demo_phone_makes_every_alert_ambiguous_until_an_id_is_given(monkeypatch):
    monkeypatch.setattr(settings, "demo_phone", "+919999999999")
    reseed(notify_now=True)
    ids = alert_ids()
    text = reply("+919999999999", "2")
    assert all(f"#{i}" in text for i in ids.values())
    assert all(get_alert(i).status == AlertStatus.OPEN for i in ids.values())
    reply("+919999999999", f"{ids[(MH, HELD)]} 2")
    assert get_alert(ids[(MH, HELD)]).reason == DelayReason.NO_DRIVER
    reply("+919999999999", f"{ids[(KA01, STOPPED)]} ok")
    assert get_alert(ids[(KA01, STOPPED)]).status == AlertStatus.ACKNOWLEDGED


def test_an_id_that_was_never_sent_to_this_number_is_refused():
    ids = alert_ids()
    other = ids[(KA01, STOPPED)]
    text = reply(hub_phone("Pune"), f"{other} ok")
    assert text == f"Alert {other} isn't assigned to this number."
    assert get_alert(other).status == AlertStatus.OPEN
    assert reply(hub_phone("Pune"), "9999 2") == "Alert 9999 isn't assigned to this number."


def test_resolved_alerts_are_reported_not_changed():
    ids = alert_ids()
    update(Truck, MH, status=TruckStatus.IN_TRANSIT, current_hub_id=None)
    run_rules()
    assert get_alert(ids[(MH, HELD)]).status == AlertStatus.RESOLVED
    assert reply(hub_phone("Pune"), f"{ids[(MH, HELD)]} 2") == templates.resolved_text(
        ids[(MH, HELD)]
    )
    assert reply(hub_phone("Pune"), "2") == templates.no_open_alert_text()
    assert get_alert(ids[(MH, HELD)]).reason is None


def test_an_unknown_number_gets_the_no_open_alert_reply():
    assert reply("+910000000099", "2") == templates.no_open_alert_text()


# ---- unknown text and the log ---------------------------------------------


@pytest.mark.parametrize("text", ["hello", "7", "", "reason please"])
def test_unknown_text_gets_the_help_message_and_changes_nothing(text):
    ids = alert_ids()
    assert reply(hub_phone("Pune"), text) == templates.help_text()
    assert get_alert(ids[(MH, HELD)]).status == AlertStatus.OPEN
    assert 'e.g. "12 2"' in templates.help_text() and "1 Waiting for load" in templates.help_text()


def test_both_messages_are_logged_with_the_alert_and_the_owner_role():
    ids = alert_ids()
    reply(hub_phone("Pune"), "2")
    inbound, bot = messages_for(alert_id=ids[(MH, HELD)])[1:]
    assert (inbound.direction, inbound.body, inbound.role.value) == (
        MessageDirection.INBOUND,
        "2",
        "hub_manager",
    )
    assert (bot.direction, bot.role.value) == (MessageDirection.OUTBOUND, "hub_manager")
    assert inbound.phone == bot.phone == hub_phone("Pune")
    assert inbound.status == bot.status == MessageStatus.MOCK
    assert "acknowledged" in bot.body


def test_unmatched_replies_are_logged_without_an_alert_or_role():
    reply("+910000000099", "hello")
    inbound, bot = messages_for(phone="+910000000099")
    assert inbound.alert_id is None and inbound.role is None
    assert bot.body == templates.help_text()


def test_ack_time_comes_from_the_clock():
    ids = alert_ids()
    advance(minutes=7)
    reply(hub_phone("Pune"), "2")
    acked = get_alert(ids[(MH, HELD)]).acknowledged_at
    assert abs((acked - clock.now()).total_seconds()) < 5
    with Session(engine) as s:
        assert s.get(Alert, ids[(MH, HELD)]).created_at < acked
