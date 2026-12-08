import logging
from dataclasses import dataclass
from datetime import datetime

from sqlmodel import Session, col, select

from app import clock
from app.config import settings
from app.models import Alert, Hub, Message, Truck
from app.models.enums import AlertType, DelayReason, MessageDirection, OwnerRole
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


def _phone_for(session: Session, alert: Alert, level: int) -> str:
    """Phone of the level's owner, through the demo-phone switch; empty if unknown."""
    if level == 0:
        hub = session.get(Hub, alert.hub_id) if alert.hub_id else None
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


def _notify_one(session: Session, sender: Sender, alert: Alert, now: datetime) -> bool:
    """Message the current owner and record it; False if there is no phone."""
    level = alert.escalation_level
    phone = _phone_for(session, alert, level)
    role: OwnerRole = owner_role(level)
    if not phone:
        logger.warning("alert %s: no phone for %s, skipping", alert.id, role.value)
        return False
    body = _body(session, alert, level, now)
    outcome = sender.send(phone, body)
    session.add(
        Message(
            created_at=now,
            direction=MessageDirection.OUTBOUND,
            phone=phone,
            role=role,
            alert_id=alert.id,
            body=body,
            status=outcome.status,
            provider_sid=outcome.provider_sid,
        )
    )
    alert.notified_level = level
    alert.last_notified_at = now
    session.commit()  # the message row and notified_level land together
    return True


def notify(session: Session, sender: Sender | None = None) -> NotifyResult:
    """Message the owner of every unresolved alert whose level has not been messaged yet."""
    sender = sender or get_sender()
    now = clock.now()
    result = NotifyResult()
    alerts = session.exec(
        select(Alert)
        .where(col(Alert.status).in_(UNRESOLVED))
        .order_by(col(Alert.created_at), col(Alert.id))
    ).all()
    for alert in alerts:
        if alert.notified_level is not None and alert.notified_level >= alert.escalation_level:
            continue
        if result.sent >= settings.max_messages_per_run:
            result.capped += 1
        elif _notify_one(session, sender, alert, now):
            result.sent += 1
        else:
            result.skipped += 1
    return result
