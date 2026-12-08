import logging
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app import clock
from app.config import settings
from app.database import engine
from app.main import app
from app.models.enums import AlertStatus, DelayReason, MessageDirection, MessageStatus
from app.services import poller
from app.services.poller import poll_inbound, poll_safely
from app.services.scheduler import shutdown_scheduler, start_scheduler
from app.services.sender import validate_twilio_config
from app.sim import poll as poll_cli
from tests.helpers import (
    DELAYED,
    HELD,
    KA25,
    MH,
    advance,
    alert_ids,
    get_alert,
    hub_phone,
    messages_for,
)
from tests.twilio_helpers import FROM, TOKEN, FakeTwilioClient, notify_with


@pytest.fixture
def poll_mode(twilio_mode, monkeypatch):
    """Twilio mode with polling for incoming messages, and the alerts already messaged."""
    monkeypatch.setattr(settings, "twilio_inbound", "poll")
    notify_with(FakeTwilioClient())


def _poll(client, since=None):
    with Session(engine) as session:
        return poll_inbound(session, client, since)


def _rows(direction):
    return [m for m in messages_for() if m.direction == direction]


# ---- one reply per new message ---------------------------------------------


def test_a_new_message_gets_exactly_one_reply_like_the_webhook(poll_mode):
    fake = FakeTwilioClient()
    fake.add_message(hub_phone("Pune"), "2", sid="SMin1")
    result = _poll(fake)
    assert [(h.sid, h.phone) for h in result.handled] == [("SMin1", hub_phone("Pune"))]
    [call] = fake.calls
    assert call["to"] == f"whatsapp:{hub_phone('Pune')}" and call["from_"] == FROM
    assert call["body"] == result.handled[0].reply and "No driver" in call["body"]
    alert = get_alert(alert_ids()[(MH, HELD)])
    assert (alert.status, alert.reason) == (AlertStatus.ACKNOWLEDGED, DelayReason.NO_DRIVER)
    [inbound] = [m for m in _rows(MessageDirection.INBOUND) if m.provider_sid == "SMin1"]
    assert (inbound.status, inbound.phone) == (MessageStatus.RECEIVED, hub_phone("Pune"))
    replies = [m for m in messages_for() if m.status == MessageStatus.REPLY]
    assert [m.body for m in replies] == [call["body"]]


def test_a_second_poll_does_not_reply_again(poll_mode):
    fake = FakeTwilioClient()
    fake.add_message(hub_phone("Pune"), "2", sid="SMin1")
    _poll(fake)
    again = _poll(fake)
    assert again.handled == [] and again.ignored == [("SMin1", "already handled")]
    assert len(fake.calls) == 1


def test_the_bot_never_answers_its_own_replies(poll_mode):
    fake = FakeTwilioClient()
    fake.add_message(hub_phone("Pune"), "2")
    for _ in range(4):
        _poll(fake)
    assert len(fake.calls) == 1
    assert any(m.direction == "outbound-api" for m in fake.inbox)  # its reply is in the history


def test_outbound_and_own_number_messages_are_ignored(poll_mode):
    fake = FakeTwilioClient()
    pune = hub_phone("Pune")
    fake.add_message(pune, "2", direction="outbound-api", sid="SMout")
    fake.add_message(pune, "2", from_=FROM, sid="SMown")
    result = _poll(fake)
    assert result.handled == [] and fake.calls == []
    assert dict(result.ignored) == {
        "SMout": "not an incoming message",
        "SMown": "sent by our own number",
    }


def test_old_join_and_before_start_messages_are_ignored(poll_mode):
    fake = FakeTwilioClient()
    pune = hub_phone("Pune")
    old = clock.now() - timedelta(minutes=settings.inbound_max_age_minutes + 1)
    fake.add_message(pune, "2", sent_at=old, sid="SMold")
    fake.add_message(pune, "join cat-dog", sid="SMjoin1")
    fake.add_message(pune, "  JOIN  big-bird", sid="SMjoin2")
    result = _poll(fake)
    assert result.handled == [] and fake.calls == []
    assert dict(result.ignored) == {
        "SMold": "too old",
        "SMjoin1": "sandbox join message",
        "SMjoin2": "sandbox join message",
    }
    fake.add_message(pune, "2", sid="SMearly")
    after_start = clock.now() + timedelta(minutes=1)
    late = _poll(fake, since=after_start)
    assert dict(late.ignored)["SMearly"] == "older than the app start" and late.handled == []
    assert get_alert(alert_ids()[(MH, HELD)]).status == AlertStatus.OPEN


def test_nothing_ignored_is_stored(poll_mode):
    fake = FakeTwilioClient()
    before = len(messages_for())
    fake.add_message(hub_phone("Pune"), "join cat-dog")
    _poll(fake)
    assert len(messages_for()) == before


# ---- what is asked of Twilio ------------------------------------------------


def test_the_to_filter_comes_from_the_configured_number(poll_mode, monkeypatch):
    for configured in ("whatsapp:+17372508034", "+17372508034"):
        monkeypatch.setattr(settings, "twilio_whatsapp_from", configured)
        fake = FakeTwilioClient()
        _poll(fake)
        [call] = fake.list_calls
        assert call["to"] == "whatsapp:+17372508034" and call["limit"] == 20
        window = clock.now() - call["date_sent_after"]
        assert (
            timedelta(minutes=settings.inbound_max_age_minutes - 1) < window < timedelta(minutes=11)
        )


def test_a_message_to_another_number_is_not_listed(poll_mode):
    fake = FakeTwilioClient()
    fake.add_message(hub_phone("Pune"), "2", to="whatsapp:+10000000000")
    assert _poll(fake).listed == 0


# ---- errors and loop guards -------------------------------------------------


def test_an_error_in_one_poll_does_not_stop_the_next(poll_mode, caplog):
    fake = FakeTwilioClient()
    fake.list_fail_on = {1}
    fake.add_message(hub_phone("Pune"), "2")
    with caplog.at_level(logging.INFO):
        assert poll_safely(fake) is None
        second = poll_safely(fake)
    assert second is not None and len(second.handled) == 1
    assert "ConnectionError" in caplog.text
    assert TOKEN not in caplog.text and "network down" not in caplog.text  # type only


def test_a_failed_reply_is_logged_and_not_retried(poll_mode):
    fake = FakeTwilioClient(fail_all=True)
    fake.add_message(hub_phone("Pune"), "2")
    first = _poll(fake)
    assert (len(first.handled), first.reply_failed) == (1, 1)
    assert _poll(fake).handled == []
    assert len(fake.calls) == 1  # one attempt only, no loop


def test_the_reply_cap_leaves_the_rest_for_a_later_minute(poll_mode, monkeypatch):
    monkeypatch.setattr(settings, "bot_max_replies_per_minute", 2)
    fake = FakeTwilioClient()
    for number in range(3):
        fake.add_message(hub_phone("Pune"), "hello", sid=f"SMin{number}")
    first = _poll(fake)
    assert (len(first.handled), first.capped) == (2, 1)
    assert len(fake.calls) == 2
    assert [m.provider_sid for m in _rows(MessageDirection.INBOUND) if m.provider_sid] == [
        "SMin0",
        "SMin1",
    ]
    assert len(_poll(fake).handled) == 0  # still inside the same minute
    advance(seconds=61)
    last = _poll(fake)
    assert [h.sid for h in last.handled] == ["SMin2"] and len(fake.calls) == 3


# ---- matching without quotes ------------------------------------------------


def test_polling_cannot_see_quotes_so_it_uses_the_normal_matching(poll_mode):
    fake = FakeTwilioClient()
    phone = hub_phone("Hubballi")
    ids = alert_ids()
    held, delayed = ids[(KA25, HELD)], ids[(KA25, DELAYED)]
    fake.add_message(phone, "2", sid="SMbare")
    reply = _poll(fake).handled[0].reply
    assert str(held) in reply and str(delayed) in reply  # asks for an id
    assert get_alert(held).status == get_alert(delayed).status == AlertStatus.OPEN
    fake.add_message(phone, f"{delayed} 2", sid="SMid")
    _poll(fake)
    assert get_alert(delayed).reason == DelayReason.NO_DRIVER
    assert get_alert(held).status == AlertStatus.OPEN


# ---- the background job -----------------------------------------------------


@pytest.mark.parametrize(
    ("mode", "inbound", "starts"),
    [("mock", "poll", False), ("twilio", "webhook", False), ("twilio", "poll", True)],
)
def test_the_job_starts_only_in_twilio_poll_mode(twilio_mode, monkeypatch, mode, inbound, starts):
    monkeypatch.setattr(settings, "whatsapp_mode", mode)
    monkeypatch.setattr(settings, "twilio_inbound", inbound)
    monkeypatch.setattr(settings, "twilio_poll_seconds", 3600)  # never fires during the test
    running = start_scheduler()
    try:
        assert (running is not None) is starts
        if running:
            [job] = running.get_jobs()
            assert (job.id, job.max_instances, job.coalesce) == ("poll_inbound", 1, True)
            assert job.func is poller.poll_safely  # errors are caught inside every tick
    finally:
        shutdown_scheduler()


def test_the_app_starts_and_stops_the_jobs_with_its_lifespan(monkeypatch):
    events = []
    monkeypatch.setattr("app.main.start_scheduler", lambda: events.append("start"))
    monkeypatch.setattr("app.main.shutdown_scheduler", lambda: events.append("shutdown"))
    with TestClient(app):
        assert events == ["start"]
    assert events == ["start", "shutdown"]


def test_poll_mode_needs_no_public_url_but_webhook_mode_does(twilio_mode, monkeypatch):
    monkeypatch.setattr(settings, "public_base_url", "")
    monkeypatch.setattr(settings, "twilio_inbound", "poll")
    validate_twilio_config()
    monkeypatch.setattr(settings, "twilio_inbound", "webhook")
    with pytest.raises(RuntimeError, match="PUBLIC_BASE_URL"):
        validate_twilio_config()


# ---- python -m app.sim.poll -------------------------------------------------


@pytest.fixture
def cli_fake(poll_mode, monkeypatch):
    fake = FakeTwilioClient()
    monkeypatch.setattr(poll_cli, "make_client", lambda: fake)
    return fake


def test_once_without_yes_only_shows_what_it_would_do(cli_fake, capsys):
    cli_fake.add_message(hub_phone("Pune"), "2", sid="SMin1")
    cli_fake.add_message(hub_phone("Pune"), "join cat-dog", sid="SMjoin")
    before = len(messages_for())
    assert poll_cli.main(["--once"]) == 0
    out = capsys.readouterr().out
    assert "Listed 2 message(s)" in out and "SMin1" in out and "WOULD ANSWER" in out
    assert "ignored: sandbox join message" in out and "Dry run" in out
    assert cli_fake.calls == [] and len(messages_for()) == before
    assert get_alert(alert_ids()[(MH, HELD)]).status == AlertStatus.OPEN


def test_once_with_yes_answers_and_a_repeat_does_not(cli_fake, capsys):
    cli_fake.add_message(hub_phone("Pune"), "2", sid="SMin1")
    assert poll_cli.main(["--once", "--yes"]) == 0
    assert "answered 1" in capsys.readouterr().out
    poll_cli.main(["--once", "--yes"])
    assert len(cli_fake.calls) == 1


def test_once_does_not_apply_the_start_time_rule(cli_fake):
    earlier = clock.now() - timedelta(minutes=3)  # sent before this process started
    cli_fake.add_message(hub_phone("Pune"), "2", sent_at=earlier)
    poll_cli.main(["--once", "--yes"])
    assert len(cli_fake.calls) == 1


def test_the_loop_mode_replies_live_and_ignores_older_messages(cli_fake, monkeypatch, capsys):
    cli_fake.add_message(hub_phone("Pune"), "2", sent_at=clock.now() - timedelta(minutes=2))
    cli_fake.add_message(hub_phone("Bengaluru"), "2", sent_at=clock.now() + timedelta(seconds=30))
    monkeypatch.setattr(poll_cli.time, "sleep", lambda _s: (_ for _ in ()).throw(KeyboardInterrupt))
    assert poll_cli.main([]) == 0
    out = capsys.readouterr().out
    assert "answering live" in out and "Stopped" in out
    assert [c["to"] for c in cli_fake.calls] == [f"whatsapp:{hub_phone('Bengaluru')}"]


def test_the_poll_command_does_nothing_in_mock_mode(monkeypatch, capsys):
    monkeypatch.setattr(settings, "whatsapp_mode", "mock")
    assert poll_cli.main(["--once"]) == 1
    assert "nothing to poll" in capsys.readouterr().out
