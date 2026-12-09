import logging

import pytest
from sqlmodel import Session, select

from app.config import settings
from app.database import engine
from app.models import Alert, Message
from app.models.enums import MessageDirection, MessageStatus, OwnerRole
from app.services.notifier import notify, plan
from app.services.sender import TelegramSender, get_sender
from tests.helpers import messages_for, run_notify
from tests.telegram_helpers import CHAT, SECRET


def test_get_sender_returns_the_telegram_sender_in_telegram_mode(telegram_mode):
    assert isinstance(get_sender(), TelegramSender)


# ---- one message -------------------------------------------------------------


def test_sends_plain_text_with_no_parse_mode_and_keeps_the_message_id(telegram_mode):
    result = TelegramSender().send(f"tg:{CHAT}", "Alert #1: *held* <b>now</b>")
    assert (result.status, result.provider_sid) == (MessageStatus.SENT, f"{CHAT}:1001")
    [(method, params)] = telegram_mode.calls
    assert method == "sendMessage"
    assert params == {"chat_id": CHAT, "text": "Alert #1: *held* <b>now</b>"}  # no parse_mode


def test_a_bare_chat_id_works_too(telegram_mode):
    TelegramSender().send(CHAT, "hello")
    assert telegram_mode.sent[0]["chat_id"] == CHAT


def test_a_refused_send_becomes_failed_with_one_attempt_and_no_retry(telegram_mode, caplog):
    telegram_mode.fail_all = True
    with caplog.at_level(logging.DEBUG):
        result = TelegramSender().send(f"tg:{CHAT}", "hello")
    assert (result.status, result.provider_sid) == (MessageStatus.FAILED, None)
    assert len(telegram_mode.sent) == 1
    assert "code=403" in caplog.text and "blocked by the user" in caplog.text


def test_any_other_error_is_also_a_failed_send_that_logs_only_its_type(telegram_mode, caplog):
    telegram_mode.raise_in_send = RuntimeError(f"boom {SECRET}")
    with caplog.at_level(logging.DEBUG):
        result = TelegramSender().send(f"tg:{CHAT}", "hello")
    assert result.status == MessageStatus.FAILED
    assert "RuntimeError" in caplog.text and SECRET not in caplog.text


# ---- through the notifier: the same rules as Twilio ---------------------------


def test_the_message_row_and_notified_level_are_saved_before_the_send(telegram_mode):
    seen = []

    def during_send() -> None:
        with Session(engine) as session:
            queued = session.exec(select(Message).where(Message.status == MessageStatus.QUEUED))
            marked = [a for a in session.exec(select(Alert)) if a.notified_level is not None]
            seen.append((len(queued.all()), len(marked)))

    telegram_mode.on_send = during_send
    run_notify()
    assert seen[0] == (1, 1)  # while the first send is in flight: its row and its alert are saved


def test_the_per_run_cap_is_kept(telegram_mode, monkeypatch):
    monkeypatch.setattr(settings, "max_messages_per_run", 2)
    result = run_notify()
    assert (result.sent, result.capped) == (2, 3)
    assert len(telegram_mode.sent) == 2


def test_a_run_stops_after_the_first_failed_send_and_never_retries_it(telegram_mode):
    telegram_mode.fail_on = {1}
    first = run_notify()
    assert (first.sent, first.failed, first.not_attempted) == (0, 1, 4)
    assert len(telegram_mode.sent) == 1
    second = run_notify()  # the failed alert is not re-sent by itself; the other four go out
    assert (second.sent, second.failed) == (4, 0)
    assert len(telegram_mode.sent) == 5
    failed = [m for m in messages_for() if m.status == MessageStatus.FAILED]
    assert len(failed) == 1
    with Session(engine) as session:
        assert plan(session).send == []  # nothing is due until someone asks with --retry-failed


def test_retry_failed_resends_only_the_failed_alert(telegram_mode):
    telegram_mode.fail_on = {1}
    run_notify()
    with Session(engine) as session:
        result = notify(session, TelegramSender(), retry_failed=True)
    assert result.sent == 1 + 4  # the retry, and the four never attempted before


# ---- who receives what --------------------------------------------------------


def test_the_demo_chat_receives_every_role_and_messages_keep_their_role(telegram_mode):
    run_notify()
    rows = messages_for()
    assert {m.phone for m in rows} == {f"tg:{CHAT}"}
    assert {m.role for m in rows} == {OwnerRole.HUB_MANAGER, OwnerRole.FLEET_MANAGER}
    assert all(
        m.direction == MessageDirection.OUTBOUND and m.status == MessageStatus.SENT for m in rows
    )
    assert all(m.provider_sid.startswith(f"{CHAT}:") for m in rows)


def test_without_a_demo_chat_each_role_uses_its_own_chat(telegram_mode, monkeypatch):
    monkeypatch.setattr(settings, "telegram_demo_chat_id", "")
    monkeypatch.setattr(
        settings, "telegram_hub_chat_ids", {"Pune": "111", "Hubballi": "222", "Bengaluru": "333"}
    )
    monkeypatch.setattr(settings, "telegram_fleet_manager_chat_id", "666")
    result = run_notify()
    assert result.sent == 5
    chats = sorted(m.phone for m in messages_for())
    assert chats == ["tg:111", "tg:222", "tg:222", "tg:333", "tg:666"]


def test_a_role_with_no_chat_is_skipped_not_sent(telegram_mode, monkeypatch):
    monkeypatch.setattr(settings, "telegram_demo_chat_id", "")
    monkeypatch.setattr(settings, "telegram_hub_chat_ids", {"Pune": "111"})
    result = run_notify()
    assert (result.sent, result.skipped) == (1, 4)
    assert [m.phone for m in messages_for()] == ["tg:111"]


def test_messages_endpoint_lists_telegram_recipients_with_their_role(telegram_mode, client):
    run_notify()
    rows = client.get("/messages").json()
    assert {(r["phone"], r["role"]) for r in rows} == {
        (f"tg:{CHAT}", "hub_manager"),
        (f"tg:{CHAT}", "fleet_manager"),
    }
    assert len(client.get("/messages", params={"phone": f"tg:{CHAT}"}).json()) == 5


def test_chat_id_settings_accept_numbers_in_json(monkeypatch):
    monkeypatch.setenv("TELEGRAM_HUB_CHAT_IDS", '{"Pune": 111}')
    assert type(settings)().telegram_hub_chat_ids == {"Pune": "111"}


@pytest.mark.parametrize(
    ("level", "hub", "expected"),
    [(0, "Pune", "tg:111"), (0, "Nowhere", ""), (1, None, "tg:666"), (2, None, "tg:777")],
)
def test_telegram_recipient_by_level(monkeypatch, level, hub, expected):
    monkeypatch.setattr(settings, "telegram_demo_chat_id", "")
    monkeypatch.setattr(settings, "telegram_hub_chat_ids", {"Pune": "111"})
    monkeypatch.setattr(settings, "telegram_fleet_manager_chat_id", "666")
    monkeypatch.setattr(settings, "telegram_director_chat_id", "777")
    assert settings.telegram_recipient(level, hub) == expected
