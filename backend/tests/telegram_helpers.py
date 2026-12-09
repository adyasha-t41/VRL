import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import Session

from app.database import engine
from app.services.telegram_api import TelegramError
from app.services.telegram_poller import PollResult, TelegramPoller

SECRET = "123456:TEST-SECRET-TOKEN"
CHAT = "555"


class FakeTelegram:
    """Stands in for telegram_api.call; records calls and never touches the network."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.sent: list[dict[str, Any]] = []  # params of every sendMessage
        self.updates: list[dict[str, Any]] = []  # everything Telegram would hold for the bot
        self.fail_on: set[int] = set()  # 1-based sendMessage calls that fail like Telegram would
        self.fail_all = False
        self.raise_in_send: Exception | None = None  # any other error from sendMessage
        self.get_updates_error: Exception | None = None
        self.on_send: Callable[[], None] | None = None

    def __call__(self, method: str, params: dict[str, Any] | None = None) -> Any:
        params = params or {}
        self.calls.append((method, params))
        if method == "sendMessage":
            return self._send(params)
        if method == "getUpdates":
            if self.get_updates_error:
                raise self.get_updates_error
            offset = params.get("offset")
            fresh = [u for u in self.updates if offset is None or u["update_id"] >= offset]
            return fresh[: params.get("limit", 100)]
        raise AssertionError(f"unexpected Telegram method {method}")

    def _send(self, params: dict[str, Any]) -> dict[str, Any]:
        self.sent.append(params)
        number = len(self.sent)
        if self.on_send:
            self.on_send()
        if self.raise_in_send:
            raise self.raise_in_send
        if self.fail_all or number in self.fail_on:
            raise TelegramError("Forbidden: bot was blocked by the user", 403)
        return {"message_id": 1000 + number, "chat": {"id": params["chat_id"]}}

    def add_update(
        self,
        chat_id: str | int,
        text: str | None,
        *,
        update_id: int | None = None,
        date: int | None = None,
        is_bot: bool = False,
        kind: str = "message",
    ) -> dict[str, Any]:
        """Put an update in Telegram's queue (default: a text sent just now by a person)."""
        update_id = update_id or 100 + len(self.updates)
        message: dict[str, Any] = {
            "message_id": update_id,
            "from": {"id": int(chat_id), "is_bot": is_bot, "first_name": "Test"},
            "chat": {"id": int(chat_id), "type": "private", "first_name": "Test"},
            "date": date if date is not None else int(time.time()),
        }
        if text is not None:
            message["text"] = text
        update = {"update_id": update_id, kind: message}
        self.updates.append(update)
        return update

    def get_updates_params(self) -> list[dict[str, Any]]:
        """The params of every getUpdates call."""
        return [params for method, params in self.calls if method == "getUpdates"]


def make_poller(**kwargs: Any) -> TelegramPoller:
    """A poller that started 30 minutes ago, so messages sent now are new."""
    kwargs.setdefault("since", datetime.now(UTC) - timedelta(minutes=30))
    return TelegramPoller(**kwargs)


def poll(poller: TelegramPoller) -> PollResult:
    """Run one poll in a fresh session."""
    with Session(engine) as session:
        return poller.poll(session)
