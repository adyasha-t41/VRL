from collections.abc import Callable
from datetime import datetime
from types import SimpleNamespace

from sqlmodel import Session
from twilio.base.exceptions import TwilioRestException
from twilio.request_validator import RequestValidator

from app import clock
from app.database import engine
from app.services.notifier import NotifyResult, notify
from app.services.sender import TwilioSender, whatsapp_address

TOKEN = "tok-secret-123"
BASE = "https://demo.ngrok-free.dev"
FROM = "whatsapp:+14155238886"
WEBHOOK = "/whatsapp/webhook"


class FakeTwilioClient:
    """Stands in for twilio.rest.Client; records calls and never touches the network."""

    def __init__(self, fail_on: set[int] | None = None, fail_all: bool = False) -> None:
        self.calls: list[dict] = []
        self.fail_on = fail_on or set()
        self.fail_all = fail_all
        self.on_call: Callable[[], None] | None = None
        self.messages = self
        self.inbox: list[SimpleNamespace] = []  # everything Twilio would list
        self.list_calls: list[dict] = []
        self.list_fail_on: set[int] = set()  # 1-based list calls that raise a network error

    def add_message(
        self,
        phone: str,
        body: str,
        *,
        to: str | None = None,
        from_: str | None = None,
        direction: str = "inbound",
        sent_at: datetime | None = None,
        sid: str | None = None,
    ) -> SimpleNamespace:
        """Put a message in the fake Twilio history (default: from the phone to the sandbox)."""
        sent_at = sent_at or clock.now()
        message = SimpleNamespace(
            sid=sid or f"SMin{len(self.inbox) + 1:030d}",
            direction=direction,
            from_=from_ or whatsapp_address(phone),
            to=to or FROM,
            body=body,
            date_sent=sent_at,
            date_created=sent_at,
        )
        self.inbox.append(message)
        return message

    def list(self, to=None, limit=None, **kwargs) -> list[SimpleNamespace]:
        """Like messages.list(): filtered by recipient, limited, never touches the network."""
        self.list_calls.append({"to": to, "limit": limit, **kwargs})
        if len(self.list_calls) in self.list_fail_on:
            raise ConnectionError(f"network down (token {TOKEN})")
        found = [m for m in self.inbox if to is None or m.to == to]
        return found[:limit]

    def create(self, **kwargs: str) -> SimpleNamespace:
        """Record the call, then succeed with a SID or raise like Twilio would."""
        self.calls.append(kwargs)
        if self.on_call:
            self.on_call()
        number = len(self.calls)
        self.add_message(  # a sent message appears in the history as outbound, like Twilio's
            kwargs["to"],
            kwargs["body"],
            to=kwargs["to"],
            from_=kwargs["from_"],
            direction="outbound-api",
        )
        if self.fail_all or number in self.fail_on:
            raise TwilioRestException(400, "/Messages", msg="not in the 24h window", code=63016)
        return SimpleNamespace(sid=f"SM{number:032d}")


def sender_for(client: FakeTwilioClient) -> TwilioSender:
    """A TwilioSender wired to the fake client."""
    return TwilioSender(client, FROM)


def notify_with(client: FakeTwilioClient, retry_failed: bool = False) -> NotifyResult:
    """Run the notifier once with the fake client."""
    with Session(engine) as session:
        return notify(session, sender_for(client), retry_failed)


def sign(form: dict[str, str], url: str = BASE + WEBHOOK, token: str = TOKEN) -> str:
    """The X-Twilio-Signature Twilio would send for this form."""
    return RequestValidator(token).compute_signature(url, form)
