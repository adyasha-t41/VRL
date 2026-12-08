from datetime import datetime
from typing import NamedTuple

from sqlalchemy import func, or_
from sqlmodel import Session, col, select

from app.api.schemas import (
    AlertOut,
    ConsignmentOut,
    HubOut,
    TruckDetailOut,
    TruckOut,
)
from app.config import settings
from app.models import Alert, Consignment, Driver, Hub, Truck
from app.models.enums import AlertStatus, ConsignmentStatus, OwnerRole, TruckStatus
from app.services.geo import haversine_km
from app.services.rules import is_held_at_hub, starting_level

UNRESOLVED = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED)
ON_TRUCK = (ConsignmentStatus.LOADED, ConsignmentStatus.IN_TRANSIT, ConsignmentStatus.AT_HUB)
OWNERS = (OwnerRole.HUB_MANAGER, OwnerRole.FLEET_MANAGER, OwnerRole.DIRECTOR)


class _Lookups(NamedTuple):
    """Reference data loaded once per request."""

    hubs: dict[int, Hub]
    totals: dict[str, tuple[int, int]]
    alerts: dict[str, Alert]


def minutes_between(start: datetime, end: datetime) -> int:
    """Whole minutes from start to end."""
    return int((end - start).total_seconds() // 60)


def owner_role(level: int) -> OwnerRole:
    """Map an escalation level (0, 1, 2) to who owns the alert."""
    return OWNERS[min(max(level, 0), 2)]


def hub_filter(hub_id: int):
    """SQL condition: truck is at, coming from or heading to the hub."""
    return or_(
        col(Truck.current_hub_id) == hub_id,
        col(Truck.origin_hub_id) == hub_id,
        col(Truck.destination_hub_id) == hub_id,
    )


def _load_hubs(session: Session) -> dict[int, Hub]:
    """All hubs by id."""
    return {hub.id: hub for hub in session.exec(select(Hub))}


def _load_totals(session: Session) -> dict[str, tuple[int, int]]:
    """Parcel count and total kg on each truck (loaded or in-transit parcels)."""
    rows = session.exec(
        select(
            Consignment.truck_no,
            func.count(),
            func.coalesce(func.sum(Consignment.weight_kg), 0),
        )
        .where(col(Consignment.status).in_(ON_TRUCK), col(Consignment.truck_no).is_not(None))
        .group_by(Consignment.truck_no)
    )
    return {truck_no: (count, int(kg)) for truck_no, count, kg in rows}


def _newest_alerts(session: Session) -> dict[str, Alert]:
    """Newest unresolved alert per truck."""
    query = (
        select(Alert)
        .where(col(Alert.status).in_(UNRESOLVED))
        .order_by(col(Alert.created_at).desc(), col(Alert.id).desc())
    )
    newest: dict[str, Alert] = {}
    for alert in session.exec(query):
        newest.setdefault(alert.truck_no, alert)
    return newest


def _hub_name(hubs: dict[int, Hub], hub_id: int | None) -> str | None:
    """Hub name, or None when there is no hub."""
    return hubs[hub_id].name if hub_id in hubs else None


def _load_pct(weight_kg: int, capacity_kg: int | None) -> float | None:
    """Share of capacity in use, capped at 100; None without a capacity."""
    if not capacity_kg:
        return None
    return round(min(100.0, weight_kg * 100 / capacity_kg), 1)


def _eta_minutes(truck: Truck, hubs: dict[int, Hub]) -> int | None:
    """Straight-line distance to the destination at the average speed."""
    dest = hubs.get(truck.destination_hub_id)
    on_road = truck.status in (TruckStatus.IN_TRANSIT, TruckStatus.STOPPED)
    if dest is None or not on_road or truck.last_lat is None or truck.last_lng is None:
        return None
    km = haversine_km(truck.last_lat, truck.last_lng, dest.latitude, dest.longitude)
    return round(km / settings.avg_speed_kmph * 60)


def _truck_out(truck: Truck, driver: Driver | None, ref: _Lookups, now: datetime) -> TruckOut:
    """Build one truck row, computing idle time, load, ETA and alert state."""
    count, kg = ref.totals.get(truck.truck_no, (0, 0))
    alert = ref.alerts.get(truck.truck_no)
    at_hub = truck.arrived_at_hub and truck.current_hub_id
    minutes_at_hub = minutes_between(truck.arrived_at_hub, now) if at_hub else None
    return TruckOut(
        truck_no=truck.truck_no,
        status=truck.status,
        is_loaded=truck.is_loaded,
        capacity_kg=truck.capacity_kg,
        load_pct=_load_pct(kg, truck.capacity_kg),
        parcel_count=count,
        hub_id=truck.current_hub_id,
        hub_name=_hub_name(ref.hubs, truck.current_hub_id),
        minutes_at_hub=minutes_at_hub,
        is_idle=is_held_at_hub(truck, now),
        driver_name=driver.name if driver else None,
        driver_phone=driver.phone if driver else None,
        delay_reason=alert.reason if alert else None,
        owner_role=owner_role(alert.escalation_level) if alert else None,
        origin_hub_name=_hub_name(ref.hubs, truck.origin_hub_id),
        destination_hub_name=_hub_name(ref.hubs, truck.destination_hub_id),
        eta_minutes=_eta_minutes(truck, ref.hubs),
        planned_departure=truck.planned_departure,
        ready_at=truck.ready_at,
        last_lat=truck.last_lat,
        last_lng=truck.last_lng,
        last_ping_at=truck.last_ping_at,
        minutes_since_ping=minutes_between(truck.last_ping_at, now) if truck.last_ping_at else None,
    )


def _alert_out(alert: Alert, hubs: dict[int, Hub], now: datetime) -> AlertOut:
    """Build one alert row; age stops counting once resolved."""
    return AlertOut(
        id=alert.id,
        truck_no=alert.truck_no,
        hub_id=alert.hub_id,
        hub_name=_hub_name(hubs, alert.hub_id),
        type=alert.type,
        status=alert.status,
        reason=alert.reason,
        escalation_level=alert.escalation_level,
        owner_role=owner_role(alert.escalation_level),
        is_escalated=alert.escalation_level > starting_level(alert.type),
        age_minutes=minutes_between(alert.created_at, alert.resolved_at or now),
        created_at=alert.created_at,
        last_notified_at=alert.last_notified_at,
        acknowledged_at=alert.acknowledged_at,
        resolved_at=alert.resolved_at,
    )


def alert_to_out(session: Session, alert: Alert, now: datetime) -> AlertOut:
    """One alert in the same shape as GET /alerts."""
    return _alert_out(alert, _load_hubs(session), now)


def list_hubs(session: Session) -> list[HubOut]:
    """All hubs, by id."""
    return [HubOut.model_validate(h) for h in session.exec(select(Hub).order_by(Hub.id))]


def list_trucks(
    session: Session, now: datetime, hub_id: int | None = None, truck_no: str | None = None
) -> list[TruckOut]:
    """Trucks with computed fields, optionally for one hub or one truck."""
    query = (
        select(Truck, Driver)
        .join(Driver, col(Truck.driver_id) == col(Driver.id), isouter=True)
        .order_by(Truck.truck_no)
    )
    if hub_id is not None:
        query = query.where(hub_filter(hub_id))
    if truck_no is not None:
        query = query.where(Truck.truck_no == truck_no)
    ref = _Lookups(_load_hubs(session), _load_totals(session), _newest_alerts(session))
    return [_truck_out(truck, driver, ref, now) for truck, driver in session.exec(query)]


def list_alerts(
    session: Session,
    now: datetime,
    status: AlertStatus | None = None,
    hub_id: int | None = None,
    truck_no: str | None = None,
) -> list[AlertOut]:
    """Alerts newest first, optionally filtered by status, hub or truck."""
    query = select(Alert).order_by(col(Alert.created_at).desc(), col(Alert.id).desc())
    if status is not None:
        query = query.where(Alert.status == status)
    if truck_no is not None:
        query = query.where(Alert.truck_no == truck_no)
    if hub_id is not None:
        on_hub_trucks = select(Truck.truck_no).where(hub_filter(hub_id))
        query = query.where(
            or_(col(Alert.hub_id) == hub_id, col(Alert.truck_no).in_(on_hub_trucks))
        )
    hubs = _load_hubs(session)
    return [_alert_out(alert, hubs, now) for alert in session.exec(query)]


def get_truck_detail(session: Session, now: datetime, truck_no: str) -> TruckDetailOut | None:
    """One truck with its unresolved alerts and parcels; None if unknown."""
    trucks = list_trucks(session, now, truck_no=truck_no)
    if not trucks:
        return None
    hubs = _load_hubs(session)
    alerts = [a for a in list_alerts(session, now, truck_no=truck_no) if a.status in UNRESOLVED]
    parcels = session.exec(
        select(Consignment)
        .where(Consignment.truck_no == truck_no)
        .order_by(col(Consignment.created_at), col(Consignment.lr_no))
    )
    consignments = [
        ConsignmentOut(
            lr_no=c.lr_no,
            status=c.status,
            weight_kg=c.weight_kg,
            origin_hub_name=hubs[c.origin_hub_id].name,
            destination_hub_name=hubs[c.destination_hub_id].name,
            created_at=c.created_at,
        )
        for c in parcels
    ]
    return TruckDetailOut(**trucks[0].model_dump(), alerts=alerts, consignments=consignments)
