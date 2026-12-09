import sys
from typing import Any

from app.config import settings
from app.services import telegram_api


def _name(chat: dict[str, Any]) -> str:
    """A readable name for a chat: its title, or the person's name and @username."""
    if chat.get("title"):
        return str(chat["title"])
    full = " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")]))
    username = f" @{chat['username']}" if chat.get("username") else ""
    return (full + username).strip() or "(no name)"


def chats_from(updates: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    """The distinct chats in a list of updates, with the newest text of each."""
    found: dict[int, dict[str, Any]] = {}
    for update in updates:
        message = update.get("message")
        if not message or "chat" not in message:
            continue
        chat = message["chat"]
        found[chat["id"]] = {
            "name": _name(chat),
            "type": chat.get("type", "?"),
            "text": (message.get("text") or "")[:40],
        }
    return found


def main() -> int:
    """Print the chat id of everyone who messaged the bot, to put in .env.

    This does not confirm the updates (no offset), so the server's poller can still read them.
    Stop the server first: two programs reading one bot at once conflict.
    """
    if settings.missing_telegram_settings():
        print("Set TELEGRAM_BOT_TOKEN in .env first.")
        return 1
    try:
        updates = telegram_api.call("getUpdates", {"timeout": 0, "allowed_updates": ["message"]})
    except telegram_api.TelegramError as exc:
        print(f"Telegram said: {exc}")
        return 1
    chats = chats_from(updates or [])
    if not chats:
        print("No messages found. Open your bot in Telegram, press Start, then run this again.")
        return 1
    for chat_id, info in chats.items():
        print(f"chat id {chat_id}  ({info['type']}, {info['name']}, last text {info['text']!r})")
    print("\nPut one in .env, e.g. TELEGRAM_DEMO_CHAT_ID=<chat id>  (all roles use that chat)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
