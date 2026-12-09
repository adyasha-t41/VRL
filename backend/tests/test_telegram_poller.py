import logging
from datetime import UTC, datetime, timedelta

import pytest
from sqlmodel import Session, select

from app.config import settings
from app.database import engine
from app.models import Alert
from app.models.enums import AlertStatus, DelayReason, MessageDirection, MessageStatus, OwnerRole
from app.services import telegram_poller, templates
from app.services.scheduler import shutdown_scheduler, start_scheduler
from app.services.telegram_api import TelegramError
from app.services.telegram_poller import WELCOME, poll_safely
from tests.helpers import (
    DELAYED,
    HELD,
    KA01,
    KA25,
    MH,
    STOPPED,
    advance,
    alert_ids,
    get_alert,
    messages_for,
    run_notify,
)
from tests.telegram_helpers import CHAT, SECRET, make_poller, poll


@pytest.fixture
def messaged(telegram_mode):
    """Telegram mode with the five alerts already sent to the demo chat."""
    run_notify()
    telegram_mode.sent.clear()
    telegram_mode.calls.clear()
    return telegram_mode


def _rows(direction):
    return [m for m in messages_for() if m.direction == direction]


def _unix(delta: timedelta) -> int:
    return int((datetime.now(UTC) + delta).timestamp())


# ---- the same parser and acknowledge path as WhatsApp -------------------------


def test_a_reply_acknowledges_the_alert_and_gets_one_answer(messaged):
    messaged.add_update(CHAT, "1 2", update_id=500)
    result = poll(make_poller())
    assert [(h.sid, h.phone, h.body) for h in result.handled] == [
        ("tg:update:500", f"tg:{CHAT}", "1 2")
    ]
    alert = get_alert(alert_ids()[(MH, HELD)])
    assert (alert.status, alert.reason) == (AlertStatus.ACKNOWLEDGED, DelayReason.NO_DRIVER)
    [sent] = messaged.sent
    assert sent["chat_id"] == CHAT and sent["text"] == result.handled[0].reply
    assert "No driver" in sent["text"] and "parse_mode" not in sent


def test_both_rows_are_logged_with_the_update_id_and_the_alert_role(messaged):
    messaged.add_update(CHAT, "1 2", update_id=500)
    poll(make_poller())
    [received] = _rows(MessageDirection.INBOUND)
    assert (received.status, received.provider_sid, received.phone) == (
        MessageStatus.RECEIVED,
        "tg:update:500",
        f"tg:{CHAT}",
    )
    assert received.role == OwnerRole.HUB_MANAGER and received.alert_id == alert_ids()[(MH, HELD)]
    reply = [m for m in _rows(MessageDirection.OUTBOUND) if m.status == MessageStatus.REPLY]
    assert [m.provider_sid for m in reply] == ["tg:update:500"]


def test_a_fleet_alert_can_be_acknowledged_with_a_plain_ok(messaged):
    messaged.add_update(CHAT, f"ok {alert_ids()[(KA01, STOPPED)]}")
    poll(make_poller())
    assert get_alert(alert_ids()[(KA01, STOPPED)]).status == AlertStatus.ACKNOWLEDGED


@pytest.fixture
def own_chats(messaged, monkeypatch):
    """Separate chats per role, with the alerts messaged to them (no demo chat)."""
    monkeypatch.setattr(settings, "telegram_demo_chat_id", "")
    monkeypatch.setattr(settings, "telegram_hub_chat_ids", {"Pune": "111", "Hubballi": "222"})
    monkeypatch.setattr(settings, "telegram_fleet_manager_chat_id", "666")
    with Session(engine) as session:
        for alert in session.exec(select(Alert)):
            alert.notified_level = None
        session.commit()
    messaged.sent.clear()
    run_notify()
    messaged.sent.clear()
    messaged.calls.clear()
    return messaged


def test_an_explicit_id_only_works_for_an_alert_that_chat_was_messaged_about(own_chats):
    fleet_alert = alert_ids()[(KA01, STOPPED)]  # sent to the fleet chat 666, not to Pune's 111
    own_chats.add_update("111", f"{fleet_alert} 2")
    result = poll(make_poller())
    assert get_alert(fleet_alert).status == AlertStatus.OPEN
    assert result.handled[0].reply == templates.not_assigned_text(fleet_alert)
    assert own_chats.sent[0]["chat_id"] == "111"


def test_each_chat_can_answer_its_own_alert(own_chats):
    own_chats.add_update("222", f"{alert_ids()[(KA25, DELAYED)]} 1")
    poll(make_poller())
    assert get_alert(alert_ids()[(KA25, DELAYED)]).status == AlertStatus.ACKNOWLEDGED


# ---- what is ignored -----------------------------------------------------------


def _ignored(result):
    return [reason for _sid, reason in result.ignored]


def test_old_messages_are_ignored_and_not_answered(messaged):
    messaged.add_update(CHAT, "1 2", date=_unix(timedelta(minutes=-11)))
    result = poll(make_poller())
    assert _ignored(result) == ["too old"] and result.handled == []
    assert messaged.sent == [] and get_alert(alert_ids()[(MH, HELD)]).status == AlertStatus.OPEN


def test_messages_from_before_the_app_started_are_ignored(messaged):
    messaged.add_update(CHAT, "1 2", date=_unix(timedelta(minutes=-5)))
    result = poll(make_poller(since=datetime.now(UTC)))
    assert _ignored(result) == ["older than the app start"] and messaged.sent == []


def test_the_age_check_uses_real_time_not_the_simulator_clock(messaged):
    advance(hours=5)  # the simulator's clock runs ahead; Telegram's dates are real
    messaged.add_update(CHAT, "1 2")
    assert len(poll(make_poller()).handled) == 1


def test_messages_from_bots_are_ignored(messaged):
    messaged.add_update(CHAT, "1 2", is_bot=True)
    result = poll(make_poller())
    assert _ignored(result) == ["sent by a bot"] and messaged.sent == []


@pytest.mark.parametrize(
    ("text", "kind", "reason"),
    [(None, "message", "no text"), ("1 2", "edited_message", "not a message")],
)
def test_updates_that_are_not_text_messages_are_ignored(messaged, text, kind, reason):
    messaged.add_update(CHAT, text, kind=kind)
    result = poll(make_poller())
    assert _ignored(result) == [reason] and messaged.sent == []


def test_a_duplicate_update_is_never_answered_twice(messaged):
    messaged.add_update(CHAT, "1 2", update_id=500)
    assert len(poll(make_poller()).handled) == 1
    # a restart forgets the offset, so Telegram delivers the same update again
    again = poll(make_poller())
    assert _ignored(again) == ["already handled"] and again.handled == []
    assert len(messaged.sent) == 1 and len(_rows(MessageDirection.INBOUND)) == 1


def test_a_chat_that_was_never_configured_is_ignored_silently(messaged):
    messaged.add_update("999", "1 2")
    result = poll(make_poller())
    assert _ignored(result) == ["unknown chat"] and result.handled == []
    assert messaged.sent == []
    assert [m for m in messages_for() if m.phone == "tg:999"] == []
    assert get_alert(alert_ids()[(MH, HELD)]).status == AlertStatus.OPEN


def test_with_a_demo_chat_only_that_chat_is_accepted(messaged, monkeypatch):
    monkeypatch.setattr(settings, "telegram_fleet_manager_chat_id", "666")  # ignored: demo wins
    messaged.add_update("666", "1 2")
    assert _ignored(poll(make_poller())) == ["unknown chat"]


# ---- /start --------------------------------------------------------------------


@pytest.mark.parametrize("text", ["/start", "/start hello", "/START@VrlBot"])
def test_start_gets_a_short_welcome_even_from_a_stranger(messaged, text):
    messaged.add_update("999", text, update_id=700)
    result = poll(make_poller())
    assert [h.reply for h in result.handled] == [WELCOME]
    assert messaged.sent == [{"chat_id": "999", "text": WELCOME}]
    [received] = _rows(MessageDirection.INBOUND)
    assert (received.phone, received.alert_id, received.provider_sid) == (
        "tg:999",
        None,
        "tg:update:700",
    )


def test_start_is_answered_once_and_counts_toward_the_reply_cap(messaged, monkeypatch):
    monkeypatch.setattr(settings, "bot_max_replies_per_minute", 1)
    messaged.add_update("999", "/start", update_id=700)
    messaged.add_update("998", "/start", update_id=701)
    result = poll(make_poller())
    assert (len(result.handled), result.capped) == (1, 1)


# ---- offset, cap, failures -----------------------------------------------------


def test_the_offset_moves_past_each_update_so_nothing_is_asked_for_twice(messaged):
    messaged.add_update(CHAT, "1 2", update_id=500)
    messaged.add_update("999", "hi", update_id=501)  # ignored, but still confirmed
    poller = make_poller()
    poll(poller)
    assert poller.offset == 502
    poll(poller)
    first, second = messaged.get_updates_params()
    assert "offset" not in first and second["offset"] == 502
    assert len(messaged.sent) == 1


def test_updates_over_the_reply_cap_wait_and_are_answered_later(messaged, monkeypatch):
    monkeypatch.setattr(settings, "bot_max_replies_per_minute", 2)
    for number in (500, 501, 502):
        messaged.add_update(CHAT, "hello", update_id=number)
    poller = make_poller()
    result = poll(poller)
    assert (len(result.handled), result.capped) == (2, 1)
    assert poller.offset == 502  # the capped update is asked for again, not skipped
    assert poll(poller).capped == 1  # still inside the same minute
    advance(seconds=61)
    later = poll(poller)
    assert [h.sid for h in later.handled] == ["tg:update:502"] and poller.offset == 503


def test_a_failed_reply_is_counted_and_never_retried(messaged):
    messaged.fail_on = {1}
    messaged.add_update(CHAT, "1 2", update_id=500)
    poller = make_poller()
    result = poll(poller)
    assert (len(result.handled), result.reply_failed) == (1, 1)
    poll(poller)
    assert len(messaged.sent) == 1  # one attempt only
    assert get_alert(alert_ids()[(MH, HELD)]).status == AlertStatus.ACKNOWLEDGED  # the ack stuck


# ---- the scheduled job ---------------------------------------------------------


def test_a_failing_poll_is_logged_without_the_token_and_the_next_one_still_runs(messaged, caplog):
    messaged.get_updates_error = TelegramError("Conflict: other getUpdates request", 409)
    poller = make_poller()
    with caplog.at_level(logging.DEBUG):
        assert poll_safely(poller) is None
    assert "TelegramError" in caplog.text and "409" in caplog.text and SECRET not in caplog.text
    messaged.get_updates_error = RuntimeError(f"boom {SECRET}")
    with caplog.at_level(logging.DEBUG):
        assert poll_safely(poller) is None
    assert SECRET not in caplog.text
    messaged.get_updates_error = None
    messaged.add_update(CHAT, "1 2")
    assert len(poll_safely(poller).handled) == 1


def test_telegram_mode_starts_one_poll_job_and_other_modes_start_none(telegram_mode):
    try:
        scheduler = start_scheduler()
        [job] = scheduler.get_jobs()
        assert (job.id, job.max_instances, job.coalesce) == ("poll_telegram", 1, True)
        assert job.func is telegram_poller.poll_safely
        assert abs((job.args[0].since - datetime.now(UTC)).total_seconds()) < 5
    finally:
        shutdown_scheduler()


def test_mock_mode_starts_no_telegram_job():
    assert start_scheduler() is None
