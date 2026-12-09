from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from app.models.enums import (
    AlertStatus,
    AlertType,
    ConsignmentStatus,
    DelayReason,
    EventType,
    MessageDirection,
    MessageStatus,
    OwnerRole,
    TruckStatus,
)


class HubOut(BaseModel):
    """A hub with its manager contact."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    latitude: float
    longitude: float
    manager_name: str | None
    manager_phone: str | None


class ConsignmentOut(BaseModel):
    """A parcel, with hub names resolved."""

    lr_no: str
    status: ConsignmentStatus
    weight_kg: int | None
    origin_hub_name: str
    destination_hub_name: str
    created_at: datetime


class AckRequest(BaseModel):
    """Optional body for acknowledging an alert."""

    reason: DelayReason | None = None


class AlertOut(BaseModel):
    """An alert with its truck, hub and who it currently sits with."""

    id: int
    truck_no: str
    hub_id: int | None
    hub_name: str | None
    type: AlertType
    status: AlertStatus
    reason: DelayReason | None
    escalation_level: int
    owner_role: OwnerRole
    is_escalated: bool
    age_minutes: int
    created_at: datetime
    last_notified_at: datetime | None
    acknowledged_at: datetime | None
    resolved_at: datetime | None


class TruckOut(BaseModel):
    """A truck with computed fields (idle, load, ETA) worked out at read time."""

    truck_no: str
    status: TruckStatus
    is_loaded: bool
    capacity_kg: int | None
    load_pct: float | None
    parcel_count: int
    hub_id: int | None
    hub_name: str | None
    minutes_at_hub: int | None
    is_idle: bool
    driver_name: str | None
    driver_phone: str | None
    delay_reason: DelayReason | None
    owner_role: OwnerRole | None
    origin_hub_name: str | None
    destination_hub_name: str | None
    eta_minutes: int | None
    planned_departure: datetime | None
    ready_at: datetime | None
    last_lat: float | None
    last_lng: float | None
    last_ping_at: datetime | None
    minutes_since_ping: int | None


class TruckDetailOut(TruckOut):
    """One truck with its unresolved alerts and its parcels."""

    alerts: list[AlertOut]
    consignments: list[ConsignmentOut]


class KpiOut(BaseModel):
    """Numbers for the top of the dashboard."""

    as_of: datetime
    total_trucks: int
    in_transit: int
    at_hub: int
    in_workshop: int
    stopped: int
    idle_trucks: int
    avg_minutes_at_hub: int | None
    on_time_departure_pct: int | None
    open_alerts: int
    acknowledged_alerts: int
    escalated_alerts: int
    delay_reason_counts: dict[DelayReason, int]
    reason_pending: int


class MessageOut(BaseModel):
    """One WhatsApp message in the log."""

    id: int
    created_at: datetime
    direction: MessageDirection
    phone: str
    role: OwnerRole | None
    alert_id: int | None
    body: str
    status: MessageStatus
    provider_sid: str | None


class IncomingIn(BaseModel):
    """A pretend incoming WhatsApp message (mock mode)."""

    from_phone: str
    body: str


class IncomingOut(BaseModel):
    """The bot's reply to an incoming message."""

    reply: str


class PingIn(BaseModel):
    """One GPS reading; ts must carry a timezone."""

    truck_no: str
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    ts: AwareDatetime
    speed_kmph: float | None = Field(default=None, ge=0)


class PingOut(BaseModel):
    """What a ping did: whether it was stored and the truck's state afterwards."""

    stored: bool
    status: TruckStatus
    current_hub_id: int | None
    events: list[EventType]


class SimStartIn(BaseModel):
    """Optional settings for POST /sim/start."""

    factor: float | None = Field(default=None, ge=1, le=1000)


class SimStatusOut(BaseModel):
    """State of the simulator."""

    running: bool
    factor: float
    simulated_time: datetime


class ConfigOut(BaseModel):
    """What the frontend may know about the server's settings: only the WhatsApp mode."""

    whatsapp_mode: Literal["mock", "twilio", "telegram"]
