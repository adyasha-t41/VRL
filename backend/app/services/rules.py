from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlmodel import Session, col, select

from app import clock
from app.config import settings
from app.models import Alert, Ping, Truck
from app.models.enums import AlertStatus, AlertType, DelayReason, TruckStatus

UNRESOLVED = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED)
ROAD_ALERTS = (AlertType.STOPPED_ON_ROUTE, AlertType.GPS_OFFLINE)


@dataclass
class RuleResult:
    """What one evaluate() run changed."""

    created: int = 0
    resolved: int = 0
    escalated: int = 0


def starting_level(alert_type: AlertType) -> int:
    """Road alerts start with the fleet manager (1); the rest with the hub manager (0)."""
    return 1 if alert_type in ROAD_ALERTS else 0


def _older_than(moment: datetime | None, now: datetime, delta: timedelta) -> bool:
    """True if the moment is set and more than delta ago."""
    return moment is not None and now - moment > delta


def is_held_at_hub(truck: Truck, now: datetime) -> bool:
    """At a hub, loaded, and there longer than the idle threshold."""
    limit = timedelta(hours=settings.hub_idle_hours)
    return (
        truck.status == TruckStatus.AT_HUB
        and truck.is_loaded
        and _older_than(truck.arrived_at_hub, now, limit)
    )


def is_departure_delayed(truck: Truck, now: datetime) -> bool:
    """At a hub, loaded, and past the planned departure by more than the threshold."""
    limit = timedelta(minutes=settings.departure_delayed_min)
    return (
        truck.status == TruckStatus.AT_HUB
        and truck.is_loaded
        and _older_than(truck.planned_departure, now, limit)
    )


def is_ready_not_dispatched(truck: Truck, now: datetime) -> bool:
    """In the workshop with the work finished longer ago than the threshold."""
    limit = timedelta(minutes=settings.ready_not_dispatched_min)
    return truck.status == TruckStatus.IN_WORKSHOP and _older_than(truck.ready_at, now, limit)


def is_gps_offline(truck: Truck, now: datetime) -> bool:
    """No ping for longer than the offline threshold."""
    return _older_than(truck.last_ping_at, now, timedelta(minutes=settings.gps_offline_min))


def stopped_since(session: Session, truck: Truck) -> datetime | None:
    """Start of the unbroken run of speed-0 pings ending at the newest ping."""
    pings = session.exec(
        select(Ping).where(Ping.truck_no == truck.truck_no).order_by(col(Ping.ts).desc())
    )
    since = None
    for ping in pings:
        if ping.speed_kmph != 0:
            break
        since = ping.ts
    return since


def is_stopped_on_route(session: Session, truck: Truck, now: datetime) -> bool:
    """Status stopped and the newest pings show speed 0 for long enough."""
    if truck.status != TruckStatus.STOPPED:
        return False
    since = stopped_since(session, truck)
    return since is not None and now - since >= timedelta(minutes=settings.stopped_on_route_min)


def detect(session: Session, truck: Truck, now: datetime) -> set[AlertType]:
    """Alert types whose condition currently holds for the truck."""
    checks = {
        AlertType.HELD_AT_HUB: is_held_at_hub(truck, now),
        AlertType.DEPARTURE_DELAYED: is_departure_delayed(truck, now),
        AlertType.STOPPED_ON_ROUTE: is_stopped_on_route(session, truck, now),
        AlertType.GPS_OFFLINE: is_gps_offline(truck, now),
        AlertType.READY_NOT_DISPATCHED: is_ready_not_dispatched(truck, now),
    }
    return {alert_type for alert_type, holds in checks.items() if holds}


def _unresolved_by_truck(session: Session) -> dict[str, dict[AlertType, Alert]]:
    """Unresolved alerts grouped by truck, then by type."""
    grouped: dict[str, dict[AlertType, Alert]] = {}
    for alert in session.exec(select(Alert).where(col(Alert.status).in_(UNRESOLVED))):
        grouped.setdefault(alert.truck_no, {})[alert.type] = alert
    return grouped


def _is_no_reply(alert: Alert, now: datetime) -> bool:
    """Level 0, notified long enough ago, and no reason or acknowledgement yet."""
    limit = timedelta(minutes=settings.escalate_fleet_no_reply_min)
    return (
        alert.escalation_level == 0
        and alert.reason is None
        and alert.acknowledged_at is None
        and alert.last_notified_at is not None
        and now - alert.last_notified_at >= limit
    )


def _escalate(alert: Alert, now: datetime) -> bool:
    """Raise the level from age and the no-reply rule; levels never go down."""
    level = alert.escalation_level
    if _is_no_reply(alert, now):
        alert.reason = DelayReason.NO_REPLY
        level = max(level, 1)
    age = now - alert.created_at
    if age >= timedelta(hours=settings.escalate_director_hours):
        level = 2
    elif age >= timedelta(hours=settings.escalate_fleet_hours):
        level = max(level, 1)
    changed = level > alert.escalation_level
    alert.escalation_level = level
    return changed


def _sync_truck(
    session: Session,
    truck: Truck,
    existing: dict[AlertType, Alert],
    now: datetime,
    result: RuleResult,
) -> None:
    """Create missing alerts, resolve cleared ones, escalate the rest."""
    active = detect(session, truck, now)
    for alert_type in active - existing.keys():
        session.add(
            Alert(
                truck_no=truck.truck_no,
                hub_id=truck.current_hub_id,
                type=alert_type,
                escalation_level=starting_level(alert_type),
                created_at=now,
            )
        )
        result.created += 1
    for alert_type, alert in existing.items():
        if alert_type in active:
            result.escalated += _escalate(alert, now)
        else:
            alert.status = AlertStatus.RESOLVED
            alert.resolved_at = now
            result.resolved += 1


def evaluate(session: Session) -> RuleResult:
    """Create, escalate and resolve alerts from the current state; safe to rerun."""
    now = clock.now()
    result = RuleResult()
    unresolved = _unresolved_by_truck(session)
    for truck in session.exec(select(Truck)):
        _sync_truck(session, truck, unresolved.get(truck.truck_no, {}), now, result)
    session.commit()
    return result
