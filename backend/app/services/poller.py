import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlmodel import Session, col, func, select

from app import clock
from app.config import settings
from app.database import engine
from app.models import Message
from app.models.enums import MessageDirection, MessageStatus
from app.services import inbound
from app.services.sender import Sender, TwilioSender, plain_phone, whatsapp_address

logger = logging.getLogger(__name__)
LIST_LIMIT = 20


@dataclass
class Candidate:
    """One message Twilio listed, and why it will be ignored (None means it will be handled)."""

    sid: str
    phone: str
    body: str
    sent_at: datetime | None
    reason: str | None


@dataclass
class Handled:
    """An incoming message the bot answered."""

    sid: str
    phone: str
    body: str
    reply: str


@dataclass
class PollResult:
    """What one poll did."""

    listed: int = 0
    handled: list[Handled] = field(default_factory=list)
    ignored: list[tuple[str, str]] = field(default_factory=list)  # (sid, reason)
    capped: int = 0  # left for a later tick because of the replies-per-minute cap
    reply_failed: int = 0


def _sent_at(message: Any) -> datetime | None:
    """When Twilio says the message was sent, as an aware UTC time."""
    moment = getattr(message, "date_sent", None) or getattr(message, "date_created", None)
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _fetch(client: Any, now: datetime) -> list[Any]:
    """Recent messages sent TO the sandbox number, oldest first (the date filter is day-level)."""
    listed = client.messages.list(
        to=whatsapp_address(settings.twilio_whatsapp_from),
        date_sent_after=now - timedelta(minutes=settings.inbound_max_age_minutes),
        limit=LIST_LIMIT,
    )
    far_future = datetime.max.replace(tzinfo=UTC)
    return sorted(listed, key=lambda m: _sent_at(m) or far_future)


def _already_handled(session: Session, sid: str) -> bool:
    """True if this MessageSid is stored as an inbound row (the same dedupe as the webhook)."""
    found = session.exec(
        select(Message.id).where(
            Message.provider_sid == sid, Message.direction == MessageDirection.INBOUND
        )
    ).first()
    return found is not None


def _reason_to_ignore(
    session: Session, message: Any, now: datetime, since: datetime | None
) -> str | None:
    """Why a listed message must not be answered, or None."""
    sent_at = _sent_at(message)
    if message.direction != "inbound":
        return "not an incoming message"
    if plain_phone(message.from_ or "") == plain_phone(settings.twilio_whatsapp_from):
        return "sent by our own number"
    if sent_at is None:
        return "no timestamp"
    if since is not None and sent_at < since:
        return "older than the app start"
    if sent_at < now - timedelta(minutes=settings.inbound_max_age_minutes):
        return "too old"
    if (message.body or "").strip().lower().startswith("join "):
        return "sandbox join message"
    if _already_handled(session, message.sid):
        return "already handled"
    return None


def inspect_inbound(
    session: Session, client: Any, since: datetime | None = None
) -> tuple[int, list[Candidate]]:
    """Classify what Twilio lists without acting; returns (listed count, candidates)."""
    now = clock.now()
    listed = _fetch(client, now)
    return len(listed), [
        Candidate(
            m.sid,
            plain_phone(m.from_ or ""),
            m.body or "",
            _sent_at(m),
            _reason_to_ignore(session, m, now, since),
        )
        for m in listed
    ]


def _replies_last_minute(session: Session) -> int:
    """Bot replies logged in the last 60 seconds (also counts webhook replies)."""
    return session.exec(
        select(func.count(col(Message.id))).where(
            Message.status == MessageStatus.REPLY,
            Message.created_at >= clock.now() - timedelta(seconds=60),
        )
    ).one()


def poll_inbound(
    session: Session, client: Any, since: datetime | None = None, sender: Sender | None = None
) -> PollResult:
    """Answer each new incoming message once, exactly like the webhook would."""
    sender = sender or TwilioSender(client, settings.twilio_whatsapp_from)
    listed, candidates = inspect_inbound(session, client, since)
    result = PollResult(listed=listed)
    budget = settings.bot_max_replies_per_minute - _replies_last_minute(session)
    for index, item in enumerate(candidates):
        if item.reason:
            result.ignored.append((item.sid, item.reason))
            continue
        if budget <= 0:
            result.capped = sum(1 for c in candidates[index:] if not c.reason)
            logger.warning("reply cap reached; %s message(s) wait for a later poll", result.capped)
            break
        reply = inbound.handle_incoming(session, item.phone, item.body, sid=item.sid)
        budget -= 1
        if sender.send(item.phone, reply).status == MessageStatus.FAILED:
            result.reply_failed += 1  # logged by the sender; never retried
        result.handled.append(Handled(item.sid, item.phone, item.body, reply))
    return result


def poll_safely(client: Any, since: datetime | None = None) -> PollResult | None:
    """One poll in its own session; any error is logged (type only) so the next tick still runs."""
    try:
        with Session(engine) as session:
            result = poll_inbound(session, client, since)
    except Exception as exc:  # a failed tick must never stop the schedule
        logger.warning("poll failed: %s code=%s", type(exc).__name__, getattr(exc, "code", None))
        return None
    if result.handled:
        logger.info("poll answered %s incoming message(s)", len(result.handled))
    return result
