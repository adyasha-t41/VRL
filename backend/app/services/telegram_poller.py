import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import Session

from app.config import TELEGRAM_PREFIX, settings
from app.database import engine
from app.models.enums import MessageStatus
from app.services import inbound, telegram_api
from app.services.poller import Handled, PollResult, _already_handled, _replies_last_minute
from app.services.sender import Sender, TelegramSender

logger = logging.getLogger(__name__)
FETCH_LIMIT = 100
WELCOME = (
    "Hi, I'm the VRL Control Tower bot. Once this chat is linked by an admin, alerts arrive "
    "here. Reply with the alert number and a choice, e.g. '1 2', or 'ok 5'."
)


def _now() -> datetime:
    """Real time: Telegram dates are real, so the simulator's clock offset must not apply."""
    return datetime.now(UTC)


def _sid(update: dict[str, Any]) -> str:
    """Dedupe key of an update, stored as the inbound row's provider_sid."""
    return f"{TELEGRAM_PREFIX}update:{update['update_id']}"


def _is_start(text: str) -> bool:
    """True for '/start' (also '/start payload' and '/start@botname')."""
    words = text.split()
    return bool(words) and words[0].split("@")[0].lower() == "/start"


class TelegramPoller:
    """Reads new Telegram messages with getUpdates and answers each one once."""

    def __init__(self, since: datetime | None = None, sender: Sender | None = None) -> None:
        self.since = since or _now()  # messages from before the app started are ignored
        self.sender = sender or TelegramSender()
        self.offset: int | None = None  # next update id to ask for; confirms everything before

    def _fetch(self) -> list[dict[str, Any]]:
        """New updates, oldest first. Passing the offset confirms earlier updates to Telegram."""
        params: dict[str, Any] = {
            "limit": FETCH_LIMIT,
            "timeout": 0,
            "allowed_updates": ["message"],
        }
        if self.offset is not None:
            params["offset"] = self.offset
        updates = telegram_api.call("getUpdates", params) or []
        return sorted(updates, key=lambda u: u["update_id"])

    def _reason_to_ignore(self, session: Session, update: dict[str, Any]) -> str | None:
        """Why an update must not be answered, or None."""
        message = update.get("message")
        if not message:
            return "not a message"
        if (message.get("from") or {}).get("is_bot"):
            return "sent by a bot"
        text = message.get("text")
        if not text:
            return "no text"
        sent_at = datetime.fromtimestamp(message.get("date", 0), UTC)
        if sent_at < self.since:
            return "older than the app start"
        if sent_at < _now() - timedelta(minutes=settings.inbound_max_age_minutes):
            return "too old"
        if _already_handled(session, _sid(update)):
            return "already handled"
        chat_id = str((message.get("chat") or {}).get("id"))
        if chat_id not in settings.telegram_chat_ids() and not _is_start(text):
            return "unknown chat"
        return None

    def _answer(self, session: Session, update: dict[str, Any]) -> Handled:
        """Run the shared parser (or the /start welcome), log both rows, and send the reply."""
        message = update["message"]
        phone = f"{TELEGRAM_PREFIX}{message['chat']['id']}"
        text, sid = message["text"], _sid(update)
        if _is_start(text):
            reply = WELCOME
            inbound.log_exchange(session, phone, text, reply, sid)
        else:
            reply = inbound.handle_incoming(session, phone, text, sid=sid)
        return Handled(sid, phone, text, reply)

    def poll(self, session: Session) -> PollResult:
        """Answer each new message once; updates over the reply cap wait for a later poll."""
        updates = self._fetch()
        reasons = [self._reason_to_ignore(session, u) for u in updates]
        result = PollResult(listed=len(updates))
        budget = settings.bot_max_replies_per_minute - _replies_last_minute(session)
        for index, (update, reason) in enumerate(zip(updates, reasons, strict=True)):
            if reason:
                result.ignored.append((_sid(update), reason))
            elif budget <= 0:
                result.capped = sum(1 for r in reasons[index:] if not r)
                logger.warning(
                    "reply cap reached; %s update(s) wait for a later poll", result.capped
                )
                break  # the offset stays on this update so it is asked for again
            else:
                handled = self._answer(session, update)
                budget -= 1
                if self.sender.send(handled.phone, handled.reply).status == MessageStatus.FAILED:
                    result.reply_failed += 1  # logged by the sender; never retried
                result.handled.append(handled)
            self.offset = update["update_id"] + 1
        return result


def poll_safely(poller: TelegramPoller) -> PollResult | None:
    """One poll in its own session; errors are logged (type only) so the next tick still runs."""
    try:
        with Session(engine) as session:
            result = poller.poll(session)
    except Exception as exc:  # a failed tick must never stop the schedule
        logger.warning(
            "telegram poll failed: %s code=%s", type(exc).__name__, getattr(exc, "code", None)
        )
        return None
    if result.handled:
        logger.info("telegram poll answered %s message(s)", len(result.handled))
    return result
