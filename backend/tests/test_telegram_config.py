import io
import json
import logging
import urllib.error

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.config import settings
from app.main import app
from app.models.enums import MessageStatus
from app.services import scheduler, telegram_api
from app.services.sender import TelegramSender, validate_telegram_config
from app.services.telegram_api import TelegramError
from app.services.telegram_poller import poll_safely
from app.sim import notify as notify_cli
from app.sim import send_test as send_test_cli
from app.sim import telegram_chats
from tests.helpers import messages_for, run_notify
from tests.telegram_helpers import CHAT, SECRET, make_poller, poll

REAL_CALL = (
    telegram_api.call
)  # the autouse guard replaces it in every test; these test the real one


# ---- settings and startup ------------------------------------------------------


def test_config_reports_the_active_channel(client, monkeypatch):
    for mode in ("mock", "twilio", "telegram"):
        monkeypatch.setattr(settings, "whatsapp_mode", mode)
        assert client.get("/config").json() == {"whatsapp_mode": mode}


def test_the_mock_reply_endpoint_is_off_in_telegram_mode(telegram_mode, client):
    body = {"from_phone": "+919000000002", "body": "1 2"}
    assert client.post("/whatsapp/mock/incoming", json=body).status_code == 404


def test_the_twilio_webhook_is_off_in_telegram_mode(telegram_mode, client):
    assert client.post("/whatsapp/webhook", data={"From": "x", "Body": "y"}).status_code == 404


def test_a_missing_token_is_reported_by_name_only(monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_mode", "telegram")
    with pytest.raises(RuntimeError) as error:
        validate_telegram_config()
    assert "TELEGRAM_BOT_TOKEN" in str(error.value)
    monkeypatch.setattr(settings, "telegram_bot_token", SecretStr(SECRET))
    validate_telegram_config()  # a token is enough to start; no chat id only warns


def test_no_chat_id_is_a_warning_not_a_failure(telegram_mode, monkeypatch, caplog):
    monkeypatch.setattr(settings, "telegram_demo_chat_id", "")
    with caplog.at_level(logging.WARNING):
        validate_telegram_config()
    assert "no chat id" in caplog.text and SECRET not in caplog.text


def test_the_app_refuses_to_start_in_telegram_mode_without_a_token(monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_mode", "telegram")
    with pytest.raises(RuntimeError, match="TELEGRAM_BOT_TOKEN"), TestClient(app):
        pass


def test_the_app_starts_the_poll_job_in_telegram_mode(telegram_mode):
    with TestClient(app):
        assert scheduler.get_scheduler().get_job("poll_telegram") is not None


def test_the_secret_is_hidden_when_settings_are_printed(telegram_mode):
    assert SECRET not in repr(settings) and SECRET not in str(settings.model_dump())
    assert SECRET not in settings.model_dump_json()


# ---- TELEGRAM_AUTO_NOTIFY: the simulator's job ---------------------------------


@pytest.mark.parametrize(
    ("mode", "auto", "expected"),
    [
        ("mock", False, True),
        ("mock", True, True),
        ("telegram", False, False),
        ("telegram", True, True),
        ("twilio", False, False),
        ("twilio", True, False),
    ],
)
def test_which_modes_notify_in_the_simulation(monkeypatch, mode, auto, expected):
    monkeypatch.setattr(settings, "whatsapp_mode", mode)
    monkeypatch.setattr(settings, "telegram_auto_notify", auto)
    assert settings.notifies_in_simulation() is expected


def test_auto_notify_defaults_to_off():
    assert type(settings)(_env_file=None).telegram_auto_notify is False


def test_with_auto_notify_off_the_simulation_tick_sends_nothing(telegram_mode):
    scheduler.run_sim_tick(0.0)
    assert telegram_mode.sent == [] and messages_for() == []


def test_with_auto_notify_on_the_simulation_tick_sends_the_alerts(telegram_mode, monkeypatch):
    monkeypatch.setattr(settings, "telegram_auto_notify", True)
    scheduler.run_sim_tick(0.0)
    assert len(telegram_mode.sent) == 5
    assert {m["chat_id"] for m in telegram_mode.sent} == {CHAT}
    assert {m.status for m in messages_for()} == {MessageStatus.SENT}
    scheduler.run_sim_tick(0.0)  # nothing new is due, so a second tick sends nothing more
    assert len(telegram_mode.sent) == 5


def test_auto_notify_keeps_the_per_run_cap(telegram_mode, monkeypatch):
    monkeypatch.setattr(settings, "telegram_auto_notify", True)
    monkeypatch.setattr(settings, "max_messages_per_run", 2)
    scheduler.run_sim_tick(0.0)
    assert len(telegram_mode.sent) == 2


def test_auto_notify_stops_after_the_first_failed_send(telegram_mode, monkeypatch):
    monkeypatch.setattr(settings, "telegram_auto_notify", True)
    telegram_mode.fail_on = {1}
    scheduler.run_sim_tick(0.0)
    assert len(telegram_mode.sent) == 1
    assert [m.status for m in messages_for()] == [MessageStatus.FAILED]


def test_auto_notify_does_nothing_outside_telegram_mode(twilio_mode, monkeypatch):
    monkeypatch.setattr(settings, "telegram_auto_notify", True)
    scheduler.run_sim_tick(0.0)
    assert messages_for() == []  # twilio still needs `notify --yes`


# ---- the real HTTP client (urlopen is faked) ------------------------------------


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


@pytest.fixture
def urlopen(monkeypatch):
    """Replace urllib's urlopen; the test sets `.answer` to a body, or `.error` to an exception."""
    seen = {}

    def fake(request, timeout):
        seen["url"], seen["body"], seen["timeout"] = request.full_url, request.data, timeout
        if seen.get("error"):
            raise seen["error"]
        return _Response(json.dumps(seen["answer"]).encode())

    seen["answer"] = {"ok": True, "result": [1]}
    monkeypatch.setattr(telegram_api.urllib.request, "urlopen", fake)
    monkeypatch.setattr(telegram_api, "call", REAL_CALL)
    return seen


def test_call_posts_json_to_the_bot_api_and_returns_the_result(telegram_mode, urlopen):
    assert telegram_api.call("sendMessage", {"chat_id": "1", "text": "hi"}) == [1]
    assert urlopen["url"] == f"https://api.telegram.org/bot{SECRET}/sendMessage"
    assert json.loads(urlopen["body"]) == {"chat_id": "1", "text": "hi"}
    assert urlopen["timeout"] == telegram_api.TIMEOUT_S


def test_call_raises_telegrams_own_description_and_code(telegram_mode, urlopen):
    urlopen["answer"] = {
        "ok": False,
        "error_code": 400,
        "description": "Bad Request: chat not found",
    }
    with pytest.raises(TelegramError, match="chat not found") as error:
        telegram_api.call("sendMessage", {})
    assert error.value.code == 400


def test_an_http_error_never_carries_the_token_or_url(telegram_mode, urlopen):
    body = json.dumps({"ok": False, "description": f"Unauthorized {SECRET}"}).encode()
    url = f"https://api.telegram.org/bot{SECRET}/getUpdates"
    urlopen["error"] = urllib.error.HTTPError(url, 401, "Unauthorized", {}, io.BytesIO(body))
    with pytest.raises(TelegramError) as error:
        telegram_api.call("getUpdates")
    assert SECRET not in str(error.value) and "api.telegram.org" not in str(error.value)
    assert error.value.code == 401 and error.value.__suppress_context__


def test_a_network_error_names_only_its_type(telegram_mode, urlopen):
    urlopen["error"] = urllib.error.URLError(f"failed https://api.telegram.org/bot{SECRET}/x")
    with pytest.raises(TelegramError) as error:
        telegram_api.call("getUpdates")
    assert str(error.value) == "network error: URLError"


def test_call_without_a_token_never_reaches_the_network(urlopen):
    with pytest.raises(TelegramError, match="TELEGRAM_BOT_TOKEN"):
        telegram_api.call("getUpdates")
    assert "url" not in urlopen


# ---- the secret never appears in logs or output --------------------------------


def test_the_token_never_appears_in_logs_or_output_whatever_fails(telegram_mode, caplog, capsys):
    caplog.set_level(logging.DEBUG)
    telegram_mode.raise_in_send = RuntimeError(f"boom {SECRET}")
    run_notify()  # a send that fails with the token in its error
    telegram_mode.get_updates_error = RuntimeError(f"boom {SECRET}")
    poll_safely(make_poller())  # a poll that fails with the token in its error
    telegram_mode.get_updates_error = TelegramError("Forbidden", 403)
    telegram_chats.main()
    send_test_cli.main(["555", "hello"])
    shown = capsys.readouterr()
    assert SECRET not in caplog.text and SECRET not in shown.out and SECRET not in shown.err
    assert "boom" not in caplog.text  # only the error type is logged, never its text


def test_a_failing_real_call_logs_no_token_through_the_sender(telegram_mode, urlopen, caplog):
    urlopen["error"] = urllib.error.URLError(f"failed https://api.telegram.org/bot{SECRET}/x")
    with caplog.at_level(logging.DEBUG):
        result = TelegramSender().send(f"tg:{CHAT}", "hello")
    assert result.status == MessageStatus.FAILED
    assert "network error: URLError" in caplog.text
    assert SECRET not in caplog.text and "api.telegram.org" not in caplog.text


# ---- the command line ---------------------------------------------------------


def test_the_chats_command_prints_chat_ids_and_does_not_confirm_updates(telegram_mode, capsys):
    telegram_mode.add_update("424242", "hello bot")
    telegram_mode.add_update("424242", "/start")
    assert telegram_chats.main() == 0
    shown = capsys.readouterr().out
    assert "424242" in shown and "TELEGRAM_DEMO_CHAT_ID" in shown and SECRET not in shown
    [params] = telegram_mode.get_updates_params()
    assert "offset" not in params  # reading must not eat the messages the server wants
    assert poll(make_poller()).listed == 2  # the server's poller still gets both messages


def test_the_chats_command_explains_when_nobody_has_written_yet(telegram_mode, capsys):
    assert telegram_chats.main() == 1
    assert "press Start" in capsys.readouterr().out


def test_the_chats_command_needs_a_token(capsys):
    assert telegram_chats.main() == 1
    assert "TELEGRAM_BOT_TOKEN" in capsys.readouterr().out


def test_notify_is_a_dry_run_in_telegram_mode_until_yes(telegram_mode, capsys):
    assert notify_cli.main([]) == 0
    out = capsys.readouterr().out
    assert "Would send 5" in out and f"tg:{CHAT}" in out and "Dry run" in out
    assert telegram_mode.sent == [] and messages_for() == []
    assert notify_cli.main(["--yes"]) == 0
    assert len(telegram_mode.sent) == 5


def test_send_test_sends_one_message_to_a_chat_id(telegram_mode, capsys):
    assert send_test_cli.main([CHAT, "hello"]) == 0
    assert telegram_mode.sent == [{"chat_id": CHAT, "text": "hello"}]
    assert "status=sent" in capsys.readouterr().out
    assert messages_for() == []  # it writes nothing to the database
