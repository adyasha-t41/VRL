import logging

import pytest
from sqlmodel import Session, select

from app.config import settings
from app.database import engine
from app.models import Alert, Hub
from app.models.enums import AlertStatus, DelayReason, MessageDirection, MessageStatus, OwnerRole
from app.services import sender
from app.services.notifier import notify
from app.services.sender import make_client as real_make_client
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
    reseed,
    run_notify,
    run_rules,
    update,
)

FLEET = "+911111111111"
DIRECTOR = "+912222222222"


def _roles(alert_id: int) -> list[str]:
    return [m.role.value for m in messages_for(alert_id=alert_id)]


# ---- who is messaged, and only once ---------------------------------------


def test_each_alert_is_messaged_once_to_the_right_owner_and_never_twice():
    ids = alert_ids()
    result = run_notify()
    assert (result.sent, result.skipped, result.capped) == (5, 0, 0)
    owners = {
        (MH, HELD): ("hub_manager", hub_phone("Pune")),
        (KA25, HELD): ("hub_manager", hub_phone("Hubballi")),
        (KA25, DELAYED): ("hub_manager", hub_phone("Hubballi")),
        (KA22, READY): ("hub_manager", hub_phone("Bengaluru")),
        (KA01, STOPPED): ("fleet_manager", FLEET),
    }
    for key, (role, phone) in owners.items():
        [message] = messages_for(alert_id=ids[key])
        assert (message.role.value, message.phone) == (role, phone)
        assert (message.direction, message.status) == (
            MessageDirection.OUTBOUND,
            MessageStatus.MOCK,
        )
    again = run_notify()
    assert (again.sent, again.skipped, again.capped) == (0, 0, 0)
    assert len(messages_for()) == 5


def test_notified_level_and_last_notified_at_are_recorded_with_the_message():
    ids = alert_ids()
    run_notify()
    hub_side, road = get_alert(ids[(MH, HELD)]), get_alert(ids[(KA01, STOPPED)])
    assert hub_side.notified_level == 0 and hub_side.last_notified_at is not None
    assert road.notified_level == 1 and road.last_notified_at is not None


def test_a_road_alert_goes_straight_to_the_fleet_manager():
    ids = alert_ids()
    run_notify()
    assert _roles(ids[(KA01, STOPPED)]) == ["fleet_manager"]
    body = messages_for(alert_id=ids[(KA01, STOPPED)])[0].body
    assert "[To: Fleet manager]" in body and "stopped on route" in body


def test_resolved_alerts_are_not_messaged():
    ids = alert_ids()
    update(Alert, ids[(MH, HELD)], status=AlertStatus.RESOLVED)
    result = run_notify()
    assert result.sent == 4
    assert messages_for(alert_id=ids[(MH, HELD)]) == []


# ---- escalation -----------------------------------------------------------


def test_escalation_messages_the_next_role_and_not_the_previous_one():
    ids = alert_ids()
    run_notify()
    advance(hours=2, minutes=1)
    refresh_pings()
    run_rules()
    run_notify()
    for key in [(MH, HELD), (KA25, HELD), (KA25, DELAYED), (KA22, READY)]:
        assert _roles(ids[key]) == ["hub_manager", "fleet_manager"]
        assert get_alert(ids[key]).notified_level == 1
    assert _roles(ids[(KA01, STOPPED)]) == ["fleet_manager"]  # already with the fleet manager
    assert [m.phone for m in messages_for(alert_id=ids[(MH, HELD)])][1] == FLEET
    advance(hours=2)
    refresh_pings()
    run_rules()
    run_notify()
    for key in [(MH, HELD), (KA25, HELD), (KA25, DELAYED), (KA22, READY)]:
        assert _roles(ids[key]) == ["hub_manager", "fleet_manager", "director"]
    assert _roles(ids[(KA01, STOPPED)]) == ["fleet_manager", "director"]
    last = messages_for(alert_id=ids[(MH, HELD)])[-1]
    assert (
        last.phone == DIRECTOR
        and "[To: Director]" in last.body
        and "unresolved for 4h" in last.body
    )
    before = {k: len(messages_for(alert_id=i)) for k, i in ids.items()}
    run_notify()
    assert {k: len(messages_for(alert_id=i)) for k, i in ids.items()} == before  # nothing re-sent


def test_a_jump_from_level_zero_to_two_messages_only_the_director():
    ids = alert_ids()
    run_notify()
    advance(hours=4, minutes=1)
    refresh_pings()
    run_rules()  # one run: level 0 straight to 2
    run_notify()
    assert _roles(ids[(MH, HELD)]) == ["hub_manager", "director"]
    assert get_alert(ids[(MH, HELD)]).notified_level == 2


def test_the_sent_time_starts_the_no_reply_timer():
    ids = alert_ids()
    run_notify()
    sent_at = get_alert(ids[(MH, HELD)]).last_notified_at
    assert sent_at is not None
    advance(minutes=29)
    refresh_pings()
    run_rules()
    assert get_alert(ids[(MH, HELD)]).escalation_level == 0
    advance(minutes=2)
    refresh_pings()
    run_rules()
    escalated = get_alert(ids[(MH, HELD)])
    assert (escalated.escalation_level, escalated.reason) == (1, DelayReason.NO_REPLY)
    run_notify()
    second = messages_for(alert_id=ids[(MH, HELD)])[1]
    assert second.role == OwnerRole.FLEET_MANAGER
    assert "did not reply" in second.body and "Sanjay Kulkarni" in second.body


# ---- missing phone and safety cap -----------------------------------------


def test_a_missing_phone_is_skipped_and_logged_not_an_error(caplog):
    ids = alert_ids()
    with Session(engine) as s:
        pune = s.exec(select(Hub).where(Hub.name == "Pune")).one().id
    update(Hub, pune, manager_phone=None)
    with caplog.at_level(logging.WARNING):
        result = run_notify()
    assert (result.sent, result.skipped) == (4, 1)
    assert "no phone for hub_manager" in caplog.text
    assert messages_for(alert_id=ids[(MH, HELD)]) == []
    assert get_alert(ids[(MH, HELD)]).notified_level is None
    update(Hub, pune, manager_phone="+919000000002")
    assert run_notify().sent == 1  # picked up once the phone exists
    assert len(messages_for(alert_id=ids[(MH, HELD)])) == 1


def test_a_missing_fleet_manager_phone_skips_the_road_alert(monkeypatch):
    monkeypatch.setattr(settings, "fleet_manager_phone", "")
    result = run_notify()
    assert (result.sent, result.skipped) == (4, 1)


def test_the_safety_cap_limits_each_run_and_nothing_is_sent_twice(monkeypatch):
    monkeypatch.setattr(settings, "max_messages_per_run", 2)
    runs = [run_notify() for _ in range(4)]
    assert [(r.sent, r.capped) for r in runs] == [(2, 3), (2, 1), (1, 0), (0, 0)]
    keys = [(m.alert_id, m.role) for m in messages_for()]
    assert len(keys) == len(set(keys)) == 5


def test_demo_phone_sends_every_message_to_one_number(monkeypatch):
    monkeypatch.setattr(settings, "demo_phone", "+919999999999")
    reseed()
    run_notify()
    assert {m.phone for m in messages_for()} == {"+919999999999"}


# ---- message text ---------------------------------------------------------


def test_hub_manager_message_asks_for_alert_number_and_reason_with_an_example():
    ids = alert_ids()
    run_notify()
    body = messages_for(alert_id=ids[(MH, HELD)])[0].body
    alert_id = ids[(MH, HELD)]
    assert body.startswith("[To: Hub manager · Pune]")
    assert f"Alert #{alert_id}: MH12AB1234 held at Pune for 6h" in body
    assert f'Reply with the alert number and the reason number, e.g. "{alert_id} 2"' in body
    for line in ["1 Waiting for load", "2 No driver", "3 Docks full", "4 Leaving now", "5 Ready"]:
        assert line in body


def test_each_alert_type_has_its_own_context_line():
    ids = alert_ids()
    run_notify()
    text = {k: messages_for(alert_id=i)[0].body for k, i in ids.items()}
    assert "past planned departure" in text[(KA25, DELAYED)]
    assert "ready for 3h 0m, not dispatched" in text[(KA22, READY)]
    assert "stopped on route for 1h 20m" in text[(KA01, STOPPED)]  # 80 minutes of speed 0


def test_fleet_message_asks_for_a_reason_on_hub_alerts_but_only_ok_on_road_alerts():
    ids = alert_ids()
    run_notify()
    advance(hours=2, minutes=1)
    refresh_pings()
    run_rules()
    run_notify()
    hub_alert = messages_for(alert_id=ids[(MH, HELD)])[1].body
    assert "Reply OK to acknowledge, or give the reason." in hub_alert
    assert f'"{ids[(MH, HELD)]} 2"' in hub_alert and "3 Docks full" in hub_alert
    road_alert = messages_for(alert_id=ids[(KA01, STOPPED)])[0].body
    assert "Reply OK to acknowledge" in road_alert and "1 Waiting for load" not in road_alert


# ---- mode -----------------------------------------------------------------


def test_seed_in_twilio_mode_sends_nothing(monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_mode", "twilio")
    monkeypatch.setattr(settings, "twilio_auth_token", "")  # no credentials, whatever .env says
    monkeypatch.setattr(sender, "make_client", real_make_client)  # undo the test guard
    reseed(notify_now=True)  # asks the seed to notify, but it must not in twilio mode
    assert messages_for() == []
    with Session(engine) as s:
        assert len(s.exec(select(Alert)).all()) == 5  # rules still ran
        with pytest.raises(RuntimeError):
            notify(s)


def test_seed_in_mock_mode_notifies_once_at_the_end():
    reseed(notify_now=True)
    assert len(messages_for()) == 5
    assert all(m.status == MessageStatus.MOCK for m in messages_for())
