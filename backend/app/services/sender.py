from typing import NamedTuple, Protocol

from app.config import settings
from app.models.enums import MessageStatus


class SendResult(NamedTuple):
    """Outcome of sending one message."""

    status: MessageStatus
    provider_sid: str | None = None


class Sender(Protocol):
    """Anything that can deliver a WhatsApp message."""

    def send(self, phone: str, body: str) -> SendResult:
        """Deliver the message and report the outcome."""
        ...


class MockSender:
    """Sends nothing; the notifier logs the message row itself."""

    def send(self, phone: str, body: str) -> SendResult:
        """Report a mock send."""
        return SendResult(MessageStatus.MOCK)


def get_sender() -> Sender:
    """The sender for the configured mode."""
    if settings.whatsapp_mode == "mock":
        return MockSender()
    raise RuntimeError("whatsapp_mode 'twilio' is not built yet (part 2)")
