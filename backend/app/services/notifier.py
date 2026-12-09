import logging
from dataclasses import dataclass
from datetime import datetime

from sqlmodel import Session, col, select

from app import clock
from app.config import settings
from app.models import Alert, Hub, Message, Truck
from app.models.enums import (
    AlertStatus,
    AlertType,
    DelayReason,
    MessageDirection,
    MessageStatus,
    OwnerRole,
)
from app.services import templates
from app.services.fleet import UNRESOLVED, minutes_between, owner_role
from app.services.rules import stopped_since
from app.services.sender import Sender, get_sender

logger = logging.getLogger(__name__)


@dataclass
class NotifyResult:
    """What one notify() run did."""

    sent: int = 0
    skipped: int = 0
    capped: int = 0
    failed: int = 0
    not_attempted: int = 0  # left untouched because an earlier send failed


@dataclass
class Planned:
    """One message a run would send."""

    alert: Alert
    level: int
    role: OwnerRole
    phone: str
    body: str
    is_retry: bool = False


@dataclass
class Plan:
    """What a run would do: messages to send, alerts without a phone, alerts over the cap."""

    send: list[Planned]
    skipped: list[Alert]
    capped: list[Planned]


def _phone_for(session: Session, alert: Alert, level: int) -> str:
    """Phone (or 'tg:<chat id>' in telegram mode) of the level's owner; empty if unknown."""
    hub = session.get(Hub, alert.hub_id) if level == 0 and alert.hub_id else None
    if settings.whatsapp_mode == "telegram":
        return settings.telegram_recipient(level, hub.name if hub else None)
    if level == 0:
        raw = hub.manager_phone if hub else None
    else:
        raw = settings.fleet_manager_phone if level == 1 else settings.director_phone
    return settings.resolve_phone(raw or "")


def _minutes_in_state(session: Session, alert: Alert, truck: Truck, now: datetime) -> int:
    """How long the condition has lasted, falling back to the alert's age."""
    since = {
        AlertType.HELD_AT_HUB: truck.arrived_at_hub,
        AlertType.DEPARTURE_DELAYED: truck.planned_departure,
        AlertType.READY_NOT_DISPATCHED: truck.ready_at,
        AlertType.GPS_OFFLINE: truck.last_ping_at,
        AlertType.STOPPED_ON_ROUTE: stopped_since(session, truck),
    }.get(alert.type) or alert.created_at
    return minutes_between(since, now)


def _body(session: Session, alert: Alert, level: int, now: datetime) -> str:
    """The message text for the alert's current owner."""
    truck = session.get(Truck, alert.truck_no)
    hub = session.get(Hub, alert.hub_id) if alert.hub_id else None
    hub_name = hub.name if hub else None
    context = templates.context_line(
        alert.type, truck.truck_no, hub_name, _minutes_in_state(session, alert, truck, now)
    )
    if level == 0:
        return templates.hub_manager_message(alert.id, hub_name or "", context)
    if level == 1:
        return templates.fleet_message(
            alert.id,
            context,
            asks_reason=alert.type in templates.HUB_SIDE_TYPES,
            note=_escalation_note(alert, hub, now),
        )
    return templates.director_message(alert.id, context, minutes_between(alert.created_at, now))


def _escalation_note(alert: Alert, hub: Hub | None, now: datetime) -> str | None:
    """Why the fleet manager is being asked; none for alerts that start with them."""
    if alert.type not in templates.HUB_SIDE_TYPES:
        return None
    if alert.reason == DelayReason.NO_REPLY and hub:
        who = f"The hub manager ({hub.manager_name})" if hub.manager_name else "The hub manager"
        return f"{who} was asked and did not reply."
    return f"Open for {templates.fmt_duration(minutes_between(alert.created_at, now))}."


def _needs_retry(session: Session, alert: Alert) -> bool:
    """True if the alert is open and its latest outbound message failed."""
    if alert.status != AlertStatus.OPEN:
        return False
    latest = session.exec(
        select(Message)
        .where(
            Message.alert_id == alert.id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.status != MessageStatus.REPLY,
        )
        .order_by(col(Message.created_at).desc(), col(Message.id).desc())
    ).first()
    return latest is not None and latest.status == MessageStatus.FAILED


def _is_due(session: Session, alert: Alert, retry_failed: bool) -> bool | None:
    """None: nothing to send; False: a first message at this level; True: a retry."""
    if alert.notified_level is None or alert.notified_level < alert.escalation_level:
        return False
    return True if retry_failed and _needs_retry(session, alert) else None


def plan(session: Session, retry_failed: bool = False) -> Plan:
    """Decide what a run would send, without sending or writing anything."""
    now = clock.now()
    result = Plan(send=[], skipped=[], capped=[])
    alerts = session.exec(
        select(Alert)
        .where(col(Alert.status).in_(UNRESOLVED))
        .order_by(col(Alert.created_at), col(Alert.id))
    ).all()
    for alert in alerts:
        is_retry = _is_due(session, alert, retry_failed)
        if is_retry is None:
            continue
        level = alert.escalation_level if not is_retry else alert.notified_level
        phone = _phone_for(session, alert, level)
        if not phone:
            logger.warning("alert %s: no phone for %s, skipping", alert.id, owner_role(level).value)
            result.skipped.append(alert)
            continue
        item = Planned(
            alert, level, owner_role(level), phone, _body(session, alert, level, now), is_retry
        )
        full = len(result.send) >= settings.max_messages_per_run
        (result.capped if full else result.send).append(item)
    return result


def _send_one(session: Session, sender: Sender, item: Planned) -> MessageStatus:
    """Record the message and notified_level first, then send, then store the outcome."""
    now = clock.now()
    alert = item.alert
    message = Message(
        created_at=now,
        direction=MessageDirection.OUTBOUND,
        phone=item.phone,
        role=item.role,
        alert_id=alert.id,
        body=item.body,
        status=MessageStatus.QUEUED,
    )
    session.add(message)
    alert.notified_level = item.level
    alert.last_notified_at = now
    session.commit()  # committed before the network call, so a crash can never re-send
    outcome = sender.send(item.phone, item.body)
    message.status = outcome.status
    message.provider_sid = outcome.provider_sid
    session.commit()
    return outcome.status


def notify(
    session: Session, sender: Sender | None = None, retry_failed: bool = False
) -> NotifyResult:
    """Send what plan() says; stop at the first failed send, which is never retried by itself."""
    sender = sender or get_sender()
    todo = plan(session, retry_failed)
    result = NotifyResult(skipped=len(todo.skipped), capped=len(todo.capped))
    for index, item in enumerate(todo.send):
        if _send_one(session, sender, item) == MessageStatus.FAILED:
            result.failed = 1
            result.not_attempted = len(todo.send) - index - 1
            break
        result.sent += 1
    return result
