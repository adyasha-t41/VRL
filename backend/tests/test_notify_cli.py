import pytest
from sqlmodel import Session

from app.config import settings
from app.database import engine
from app.models import Alert, Message
from app.models.enums import AlertStatus, MessageDirection, MessageStatus, OwnerRole
from app.services.notifier import plan
from app.sim import notify as notify_cli
from app.sim import send_test
from tests.helpers import advance, get_alert, messages_for, run_rules, update
from tests.twilio_helpers import FakeTwilioClient, notify_with, sender_for


@pytest.fixture
def fake(monkeypatch):
    """The CLIs get a fake Twilio client, so nothing can reach the network."""
    client = FakeTwilioClient()
    monkeypatch.setattr(notify_cli, "get_sender", lambda: sender_for(client))
    monkeypatch.setattr(send_test, "get_sender", lambda: sender_for(client))
    return client


def _no_sender(monkeypatch):
    """Make building a sender an error: a dry run must not even create one."""

    def boom():
        raise AssertionError("a sender was built")

    monkeypatch.setattr(notify_cli, "get_sender", boom)


# ---- notify without --yes ---------------------------------------------------


def test_twilio_dry_run_prints_the_plan_and_sends_nothing(twilio_mode, fake, monkeypatch, capsys):
    _no_sender(monkeypatch)
    assert notify_cli.main([]) == 0
    out = capsys.readouterr().out
    assert "Would send 5 message(s) (cap 20 per run)" in out
    assert "Dry run: nothing was sent" in out
    assert "hub_manager +919000000002" in out and "fleet_manager" in out
    assert "held at Pune" in out  # the exact text
    assert fake.calls == [] and messages_for() == []


def test_twilio_yes_sends_and_logs(twilio_mode, fake, capsys):
    assert notify_cli.main(["--yes"]) == 0
    assert len(fake.calls) == 5
    assert {m.status for m in messages_for()} == {MessageStatus.SENT}
    assert "sent=5" in capsys.readouterr().out


def test_the_dry_run_shows_the_cap(twilio_mode, fake, monkeypatch, capsys):
    monkeypatch.setattr(settings, "max_messages_per_run", 2)
    _no_sender(monkeypatch)
    notify_cli.main([])
    out = capsys.readouterr().out
    assert "Would send 2 message(s) (cap 2 per run); 3 over the cap" in out
    assert out.count("over the cap, not sent") == 3


def test_a_failure_makes_the_command_exit_with_1(twilio_mode, monkeypatch):
    client = FakeTwilioClient(fail_all=True)
    monkeypatch.setattr(notify_cli, "get_sender", lambda: sender_for(client))
    assert notify_cli.main(["--yes"]) == 1
    assert len(client.calls) == 1


def test_mock_mode_is_unchanged_and_needs_no_flag(capsys):
    assert notify_cli.main([]) == 0
    assert len(messages_for()) == 5
    assert {m.status for m in messages_for()} == {MessageStatus.MOCK}


# ---- --retry-failed ---------------------------------------------------------


def _fail_first_run() -> int:
    """First run fails on its first send; returns the failed alert's id."""
    notify_with(FakeTwilioClient(fail_on={1}))
    notify_with(FakeTwilioClient())  # the other four go out
    return messages_for()[0].alert_id


def test_failed_alerts_are_not_retried_unless_asked(twilio_mode):
    _fail_first_run()
    client = FakeTwilioClient()
    assert notify_with(client).sent == 0
    assert client.calls == []


def test_retry_failed_resends_only_the_failed_alert_once(twilio_mode):
    failed = _fail_first_run()
    client = FakeTwilioClient()
    result = notify_with(client, retry_failed=True)
    assert (result.sent, result.failed) == (1, 0)
    assert len(client.calls) == 1
    statuses = [m.status for m in messages_for(alert_id=failed)]
    assert statuses == [MessageStatus.FAILED, MessageStatus.SENT]
    assert notify_with(client, retry_failed=True).sent == 0  # now the latest message is sent


def test_the_retry_goes_to_the_same_owner(twilio_mode):
    failed = _fail_first_run()
    notify_with(FakeTwilioClient(), retry_failed=True)
    first, second = messages_for(alert_id=failed)
    assert (first.phone, first.role) == (second.phone, second.role)


def test_a_retry_that_fails_again_stops_the_run_and_is_not_repeated_by_itself(twilio_mode):
    notify_with(FakeTwilioClient(fail_on={1}))  # alert 1 fails
    notify_with(FakeTwilioClient(fail_on={1}))  # alert 2 fails
    assert notify_with(FakeTwilioClient()).sent == 3  # the rest go out
    client = FakeTwilioClient(fail_all=True)
    result = notify_with(client, retry_failed=True)
    assert (result.sent, result.failed, result.not_attempted) == (0, 1, 1)
    assert len(client.calls) == 1  # stopped after the first failure
    plain = FakeTwilioClient()
    assert notify_with(plain).sent == 0 and plain.calls == []  # a normal run never retries
    assert notify_with(FakeTwilioClient(), retry_failed=True).sent == 2  # both are still due


def test_the_retry_respects_the_cap(twilio_mode, monkeypatch):
    for _ in range(3):  # alerts 1, 2 and 3 each fail once
        notify_with(FakeTwilioClient(fail_on={1}))
    assert notify_with(FakeTwilioClient()).sent == 2  # alerts 4 and 5
    with Session(engine) as session:
        assert len(plan(session, retry_failed=True).send) == 3
    monkeypatch.setattr(settings, "max_messages_per_run", 2)
    client = FakeTwilioClient()
    result = notify_with(client, retry_failed=True)
    assert (result.sent, result.capped) == (2, 1)
    assert len(client.calls) == 2


def test_the_dry_run_lists_retries_and_marks_them(twilio_mode, fake, monkeypatch, capsys):
    _fail_first_run()
    _no_sender(monkeypatch)
    notify_cli.main(["--retry-failed"])
    out = capsys.readouterr().out
    assert "Would send 1 message(s)" in out and "RETRY of a failed send" in out
    notify_cli.main([])
    assert "Would send 0 message(s)" in capsys.readouterr().out
    assert fake.calls == []


def test_the_cli_retry_needs_yes_to_send(twilio_mode, fake, monkeypatch):
    _fail_first_run()
    assert notify_cli.main(["--retry-failed"]) == 0
    assert fake.calls == []
    assert notify_cli.main(["--retry-failed", "--yes"]) == 0
    assert len(fake.calls) == 1


def test_a_bot_reply_after_the_failure_does_not_hide_it(twilio_mode):
    failed = _fail_first_run()
    with Session(engine) as session:
        session.add(
            Message(
                direction=MessageDirection.OUTBOUND,
                phone="+919000000002",
                role=OwnerRole.HUB_MANAGER,
                alert_id=failed,
                body="Got it",
                status=MessageStatus.REPLY,
                provider_sid="SMin9",
            )
        )
        session.commit()
    assert notify_with(FakeTwilioClient(), retry_failed=True).sent == 1


def test_acknowledged_and_resolved_alerts_are_not_retried(twilio_mode):
    failed = _fail_first_run()
    update(Alert, failed, status=AlertStatus.ACKNOWLEDGED)
    assert notify_with(FakeTwilioClient(), retry_failed=True).sent == 0
    update(Alert, failed, status=AlertStatus.RESOLVED)
    assert notify_with(FakeTwilioClient(), retry_failed=True).sent == 0


def test_an_escalated_alert_gets_its_new_message_not_a_second_retry(twilio_mode):
    failed = _fail_first_run()  # the level 0 message failed
    advance(hours=2, minutes=1)
    run_rules()
    assert get_alert(failed).escalation_level == 1
    result = notify_with(FakeTwilioClient(), retry_failed=True)
    assert result.failed == 0
    roles = [m.role for m in messages_for(alert_id=failed)]
    assert roles == [OwnerRole.HUB_MANAGER, OwnerRole.FLEET_MANAGER]  # one message to the new owner


# ---- send_test --------------------------------------------------------------


def test_send_test_sends_exactly_one_message_and_writes_nothing(twilio_mode, fake, capsys):
    assert send_test.main(["+919876543210", "hello there"]) == 0
    assert fake.calls == [
        {"from_": "whatsapp:+14155238886", "to": "whatsapp:+919876543210", "body": "hello there"}
    ]
    assert "status=sent" in capsys.readouterr().out
    assert messages_for() == []


def test_send_test_ignores_the_demo_phone_swap(twilio_mode, fake, monkeypatch):
    monkeypatch.setattr(settings, "demo_phone", "+910000000007")
    send_test.main(["+919876543210", "x"])
    assert fake.calls[0]["to"] == "whatsapp:+919876543210"


def test_send_test_reports_a_failure_with_exit_code_1(twilio_mode, monkeypatch, capsys):
    client = FakeTwilioClient(fail_all=True)
    monkeypatch.setattr(send_test, "get_sender", lambda: sender_for(client))
    assert send_test.main(["+919876543210", "x"]) == 1
    assert "status=failed" in capsys.readouterr().out


def test_send_test_in_mock_mode_sends_nothing(fake, capsys):
    assert send_test.main(["+919876543210", "x"]) == 1
    assert fake.calls == []
    assert "mock" in capsys.readouterr().out.lower()
