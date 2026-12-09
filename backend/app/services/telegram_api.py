import json
import urllib.error
import urllib.request
from typing import Any

from app.config import settings

API_BASE = "https://api.telegram.org"
TIMEOUT_S = 10


class TelegramError(Exception):
    """A failed Telegram call. The text never contains the bot token or the request URL."""

    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


def _scrub(text: str, token: str) -> str:
    """Hide the token if it ever appears in a text we are about to raise or log."""
    return text.replace(token, "***") if token else text


def _error_from(exc: urllib.error.HTTPError, token: str) -> TelegramError:
    """Telegram explains errors in a JSON body ({"ok": false, "description": ...})."""
    try:
        body = json.load(exc)
        description = str(body.get("description") or "")
    except (ValueError, OSError):
        description = ""
    return TelegramError(_scrub(description or f"HTTP {exc.code}", token), exc.code)


def call(method: str, params: dict[str, Any] | None = None) -> Any:
    """Call one Bot API method (plain JSON, no parse mode) and return its "result".

    Raises TelegramError with a safe message; the token is only in the URL, which never
    appears in anything raised or logged from here.
    """
    token = settings.telegram_bot_token.get_secret_value().strip()
    if not token:
        raise TelegramError("TELEGRAM_BOT_TOKEN is not set")
    request = urllib.request.Request(
        f"{API_BASE}/bot{token}/{method}",
        data=json.dumps(params or {}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
            payload = json.load(response)
    except urllib.error.HTTPError as exc:
        raise _error_from(exc, token) from None
    except (OSError, ValueError) as exc:  # network down, timeout, bad JSON
        raise TelegramError(f"network error: {type(exc).__name__}") from None
    if not payload.get("ok"):
        description = _scrub(str(payload.get("description") or "request failed"), token)
        raise TelegramError(description, payload.get("error_code"))
    return payload.get("result")
