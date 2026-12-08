from collections import Counter
from datetime import datetime, timedelta

from sqlmodel import Session, col, select

from app.api.schemas import KpiOut
from app.config import settings
from app.models import Event
from app.models.enums import AlertStatus, DelayReason, EventType, TruckStatus
from app.services import fleet


def _on_time_pct(session: Session, now: datetime, hub_id: int | None) -> int | None:
    """Share of recent departures that left within the grace period; None if there are none."""
    since = now - timedelta(hours=settings.on_time_window_hours)
    query = select(Event).where(
        Event.type == EventType.DEPARTED,
        col(Event.occurred_at) >= since,
        col(Event.planned_departure).is_not(None),
    )
    if hub_id is not None:
        query = query.where(Event.hub_id == hub_id)
    events = session.exec(query).all()
    if not events:
        return None
    grace = timedelta(minutes=settings.on_time_grace_min)
    on_time = sum(1 for e in events if e.occurred_at <= e.planned_departure + grace)
    return round(on_time * 100 / len(events))


def build_kpis(session: Session, now: datetime, hub_id: int | None = None) -> KpiOut:
    """Compute the dashboard numbers from current state; nothing is stored."""
    trucks = fleet.list_trucks(session, now, hub_id)
    alerts = [
        a
        for a in fleet.list_alerts(session, now, hub_id=hub_id)
        if a.status != AlertStatus.RESOLVED
    ]
    by_status = Counter(t.status for t in trucks)
    idle = [t for t in trucks if t.is_idle]
    reasons = Counter(t.delay_reason for t in idle if t.delay_reason)
    minutes = [
        t.minutes_at_hub
        for t in trucks
        if t.status == TruckStatus.AT_HUB and t.minutes_at_hub is not None
    ]
    return KpiOut(
        as_of=now,
        total_trucks=len(trucks),
        in_transit=by_status[TruckStatus.IN_TRANSIT],
        at_hub=by_status[TruckStatus.AT_HUB],
        in_workshop=by_status[TruckStatus.IN_WORKSHOP],
        stopped=by_status[TruckStatus.STOPPED],
        idle_trucks=len(idle),
        avg_minutes_at_hub=round(sum(minutes) / len(minutes)) if minutes else None,
        on_time_departure_pct=_on_time_pct(session, now, hub_id),
        open_alerts=len(alerts),
        acknowledged_alerts=sum(1 for a in alerts if a.status == AlertStatus.ACKNOWLEDGED),
        escalated_alerts=sum(1 for a in alerts if a.escalation_level >= 1),
        delay_reason_counts={r: reasons.get(r, 0) for r in DelayReason},
        reason_pending=sum(1 for t in idle if t.delay_reason is None),
    )
