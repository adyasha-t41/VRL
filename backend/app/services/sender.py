import logging
from typing import Any, NamedTuple, Protocol

from app.config import TELEGRAM_PREFIX, settings
from app.models.enums import MessageStatus
from app.services import telegram_api

logger = logging.getLogger(__name__)
PREFIX = "whatsapp:"


class SendResult(NamedTuple):
    """Outcome of sending one message."""

    status: MessageStatus
    provider_sid: str | None = None


class Sender(Protocol):
    """Anything that can deliver a message (WhatsApp, Telegram or the mock)."""

    def send(self, phone: str, body: str) -> SendResult:
        """Deliver the message and report the outcome."""
        ...


def whatsapp_address(phone: str) -> str:
    """'+91...' becomes 'whatsapp:+91...'; an existing prefix is kept once."""
    return PREFIX + plain_phone(phone)


def plain_phone(address: str) -> str:
    """'whatsapp:+91...' becomes '+91...'; spaces are dropped."""
    address = address.strip()
    if address.lower().startswith(PREFIX):
        address = address[len(PREFIX) :]
    address = address.replace(" ", "")
    return address if address.startswith("+") or not address.isdigit() else f"+{address}"


class MockSender:
    """Sends nothing; the notifier logs the message row itself."""

    def send(self, phone: str, body: str) -> SendResult:
        """Report a mock send."""
        return SendResult(MessageStatus.MOCK)


class TwilioSender:
    """Sends through the Twilio SDK; never raises and never retries."""

    def __init__(self, client: Any, from_number: str) -> None:
        self._client = client
        self._from = whatsapp_address(from_number)

    def send(self, phone: str, body: str) -> SendResult:
        """Send one message; a failure is returned as 'failed' and logged without secrets."""
        try:
            message = self._client.messages.create(
                from_=self._from, to=whatsapp_address(phone), body=body
            )
        except Exception as exc:  # any failure must become a 'failed' row, not a crash
            logger.warning(
                "twilio send failed: %s code=%s %s",
                type(exc).__name__,
                getattr(exc, "code", None),
                getattr(exc, "msg", ""),
            )
            return SendResult(MessageStatus.FAILED)
        return SendResult(MessageStatus.SENT, message.sid)


def telegram_chat_id(address: str) -> str:
    """'tg:123' (how a chat is stored) becomes '123'; a bare id is kept."""
    address = address.strip()
    return address[len(TELEGRAM_PREFIX) :] if address.startswith(TELEGRAM_PREFIX) else address


class TelegramSender:
    """Sends plain text through the Telegram Bot API; never raises and never retries."""

    def send(self, phone: str, body: str) -> SendResult:
        """Send one message to a chat; a failure is returned as 'failed' and logged safely."""
        chat_id = telegram_chat_id(phone)
        try:
            sent = telegram_api.call("sendMessage", {"chat_id": chat_id, "text": body})
        except Exception as exc:  # any failure must become a 'failed' row, not a crash
            logger.warning(
                "telegram send failed: %s code=%s %s",
                type(exc).__name__,
                getattr(exc, "code", None),
                exc if isinstance(exc, telegram_api.TelegramError) else "",
            )
            return SendResult(MessageStatus.FAILED)
        return SendResult(MessageStatus.SENT, f"{chat_id}:{sent['message_id']}")


def validate_telegram_config() -> None:
    """Fail clearly if telegram mode lacks the bot token; warn if no chat is set."""
    missing = settings.missing_telegram_settings()
    if missing:
        raise RuntimeError(
            "WHATSAPP_MODE=telegram needs these set in .env: "
            + ", ".join(missing)
            + " (or set WHATSAPP_MODE=mock)"
        )
    if not settings.telegram_chat_ids():
        logger.warning(
            "telegram mode has no chat id set (TELEGRAM_DEMO_CHAT_ID or per-role ids): "
            "alerts will be skipped for no recipient"
        )


def validate_twilio_config() -> None:
    """Fail clearly if twilio mode lacks settings; names only, never values."""
    missing = settings.missing_twilio_settings()
    if missing:
        raise RuntimeError(
            "WHATSAPP_MODE=twilio needs these set in .env: "
            + ", ".join(missing)
            + " (or set WHATSAPP_MODE=mock)"
        )


def make_client() -> Any:
    """The real Twilio client (no network until it is used); fails if settings are missing."""
    validate_twilio_config()
    from twilio.rest import Client

    logging.getLogger("twilio.http_client").setLevel(logging.WARNING)  # keeps auth out of logs
    return Client(settings.twilio_account_sid, settings.twilio_auth_token)


def get_sender() -> Sender:
    """The sender for the configured mode."""
    if settings.whatsapp_mode == "mock":
        return MockSender()
    if settings.whatsapp_mode == "telegram":
        return TelegramSender()
    return TwilioSender(make_client(), settings.twilio_whatsapp_from)
