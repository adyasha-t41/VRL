import re
from dataclasses import dataclass

from sqlmodel import Session, col, select

from app import clock
from app.models import Alert, Message
from app.models.enums import AlertStatus, DelayReason, MessageDirection, MessageStatus
from app.services import alert_actions, templates
from app.services.fleet import owner_role

ACK_WORDS = {"ok", "okay", "ack", "acknowledge", "acknowledged"}
REASON_WORDS = {
    "waiting for load": DelayReason.WAITING_LOAD,
    "waiting load": DelayReason.WAITING_LOAD,
    "waiting": DelayReason.WAITING_LOAD,
    "load": DelayReason.WAITING_LOAD,
    "no driver": DelayReason.NO_DRIVER,
    "driver": DelayReason.NO_DRIVER,
    "docks full": DelayReason.DOCKS_FULL,
    "dock full": DelayReason.DOCKS_FULL,
    "docks": DelayReason.DOCKS_FULL,
    "leaving now": DelayReason.LEAVING_NOW,
    "leaving": DelayReason.LEAVING_NOW,
    "ready": DelayReason.READY,
}
REASON_NUMBERS = {number: reason for number, _, reason in templates.REASON_OPTIONS}


@dataclass
class Parsed:
    """What a reply says: an optional alert id plus either OK or a reason."""

    alert_id: int | None = None
    ack: bool = False
    reason: DelayReason | None = None

    @property
    def understood(self) -> bool:
        """True if the text was an OK or a known reason."""
        return self.ack or self.reason is not None


def parse(text: str) -> Parsed:
    """Read '<id> <choice>', a bare choice, or 'ok [id]'; choice is a number or words."""
    tokens = re.sub(r"[#.,!]", " ", text.lower()).split()
    alert_id = None
    if len(tokens) >= 2 and tokens[0].isdigit():
        alert_id, tokens = int(tokens[0]), tokens[1:]
    elif len(tokens) == 2 and tokens[0] in ACK_WORDS and tokens[1].isdigit():
        alert_id, tokens = int(tokens[1]), tokens[:1]
    choice = " ".join(tokens)
    if choice in ACK_WORDS:
        return Parsed(alert_id, ack=True)
    reason = REASON_NUMBERS.get(int(choice)) if choice.isdigit() else REASON_WORDS.get(choice)
    return Parsed(alert_id, reason=reason)


def _alerts_messaged(session: Session, phone: str) -> list[Alert]:
    """Alerts this phone was sent a message about, most recent message first."""
    rows = session.exec(
        select(Message.alert_id)
        .where(
            Message.phone == phone,
            Message.direction == MessageDirection.OUTBOUND,
            Message.status != MessageStatus.FAILED,  # a failed send never reached the person
            col(Message.alert_id).is_not(None),
        )
        .order_by(col(Message.created_at).desc(), col(Message.id).desc())
    ).all()
    ids = list(dict.fromkeys(rows))
    return [session.get(Alert, alert_id) for alert_id in ids]


def _pick_alert(session: Session, phone: str, parsed: Parsed) -> tuple[Alert | None, str | None]:
    """The alert a reply is about, or a reply text explaining why none could be chosen."""
    messaged = _alerts_messaged(session, phone)
    if parsed.alert_id is not None:
        alert = next((a for a in messaged if a.id == parsed.alert_id), None)
        if alert is None:
            return None, templates.not_assigned_text(parsed.alert_id)
        if alert.status == AlertStatus.RESOLVED:
            return None, templates.resolved_text(alert.id)
        return alert, None
    waiting = [a for a in messaged if a.status == AlertStatus.OPEN]
    if len(waiting) > 1:
        return None, templates.ambiguity_text(sorted(a.id for a in waiting))
    if waiting:
        return waiting[0], None
    latest = messaged[0] if messaged else None
    if latest is not None and latest.status != AlertStatus.RESOLVED:
        return latest, None
    return None, templates.no_open_alert_text()


def _apply(session: Session, alert: Alert, parsed: Parsed) -> str:
    """Record the answer through the same service the API uses; return the reply text."""
    if parsed.ack and alert.escalation_level == 0:  # hub managers must give a reason
        return templates.reason_needed_text(alert.id)
    try:
        alert_actions.acknowledge(session, alert.id, parsed.reason)
    except alert_actions.AlertResolved:
        return templates.resolved_text(alert.id)
    return templates.confirmation_text(alert.id, alert.truck_no, parsed.reason)


def _log(
    session: Session,
    phone: str,
    body: str,
    reply: str,
    alert: Alert | None,
    sid: str | None = None,
) -> None:
    """Store the incoming message and the bot's reply (mock rows, or Twilio rows if sid is set)."""
    now = clock.now()
    role = owner_role(alert.escalation_level) if alert else None
    alert_id = alert.id if alert else None
    rows = (
        (MessageDirection.INBOUND, body, MessageStatus.RECEIVED if sid else MessageStatus.MOCK),
        (MessageDirection.OUTBOUND, reply, MessageStatus.REPLY if sid else MessageStatus.MOCK),
    )
    for direction, text, status in rows:
        session.add(
            Message(
                created_at=now,
                direction=direction,
                phone=phone,
                role=role,
                alert_id=alert_id,
                body=text,
                status=status,
                provider_sid=sid,
            )
        )
    session.commit()


def log_exchange(session: Session, phone: str, body: str, reply: str, sid: str) -> None:
    """Store a message and the bot's reply that are not about any alert (e.g. Telegram /start)."""
    _log(session, phone, body, reply, None, sid)


def alert_for_sid(session: Session, sid: str) -> int | None:
    """The alert of one of our own messages, found by its Twilio SID (for quoted replies)."""
    return session.exec(
        select(Message.alert_id).where(
            Message.provider_sid == sid,
            Message.direction == MessageDirection.OUTBOUND,
            Message.status != MessageStatus.REPLY,
        )
    ).first()


def earlier_reply(session: Session, sid: str) -> str | None:
    """The reply already given to an incoming Twilio message, if it was processed before."""
    return session.exec(
        select(Message.body).where(
            Message.provider_sid == sid,
            Message.direction == MessageDirection.OUTBOUND,
            Message.status == MessageStatus.REPLY,
        )
    ).first()


def handle_incoming(
    session: Session,
    phone: str,
    body: str,
    quoted_alert_id: int | None = None,
    sid: str | None = None,
) -> str:
    """Process one incoming message; log it and the reply, and return the reply text.

    A quoted alert id is used only when the text has no id; a known sid (Twilio) that was
    already processed returns the earlier reply without acting again.
    """
    if sid and (previous := earlier_reply(session, sid)) is not None:
        return previous
    parsed = parse(body)
    if parsed.alert_id is None:
        parsed.alert_id = quoted_alert_id
    alert, reply = None, templates.help_text()
    if parsed.understood:
        alert, problem = _pick_alert(session, phone, parsed)
        reply = problem or _apply(session, alert, parsed)
    _log(session, phone, body, reply, alert, sid)
    return reply
