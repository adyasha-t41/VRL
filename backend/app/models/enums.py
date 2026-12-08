from enum import StrEnum


class TruckStatus(StrEnum):
    """Where a truck currently is in its journey."""

    AT_HUB = "at_hub"
    IN_WORKSHOP = "in_workshop"
    IN_TRANSIT = "in_transit"
    STOPPED = "stopped"


class EventType(StrEnum):
    """Geofence events produced from GPS pings."""

    ARRIVED = "arrived"
    DEPARTED = "departed"


class AlertType(StrEnum):
    """What the system detects."""

    HELD_AT_HUB = "held_at_hub"
    DEPARTURE_DELAYED = "departure_delayed"
    STOPPED_ON_ROUTE = "stopped_on_route"
    READY_NOT_DISPATCHED = "ready_not_dispatched"
    GPS_OFFLINE = "gps_offline"


class AlertStatus(StrEnum):
    """Lifecycle of an alert; escalation level is a separate field."""

    OPEN = "open"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class DelayReason(StrEnum):
    """Reason a hub manager gives over WhatsApp."""

    WAITING_LOAD = "waiting_load"
    NO_DRIVER = "no_driver"
    DOCKS_FULL = "docks_full"
    LEAVING_NOW = "leaving_now"
    READY = "ready"
    NO_REPLY = "no_reply"


class ConsignmentStatus(StrEnum):
    """Parcel status; follows its truck."""

    BOOKED = "booked"
    LOADED = "loaded"
    IN_TRANSIT = "in_transit"
    AT_HUB = "at_hub"
    DELIVERED = "delivered"


class OwnerRole(StrEnum):
    """Who an alert currently sits with, from its escalation level."""

    HUB_MANAGER = "hub_manager"
    FLEET_MANAGER = "fleet_manager"
    DIRECTOR = "director"


class MessageDirection(StrEnum):
    """Whether a WhatsApp message was sent by us or received."""

    OUTBOUND = "outbound"
    INBOUND = "inbound"


class MessageStatus(StrEnum):
    """Delivery state; mock means it was only logged, never sent."""

    MOCK = "mock"
    QUEUED = "queued"  # saved, network call not finished (a crash leaves it here, never retried)
    SENT = "sent"  # Twilio accepted it
    FAILED = "failed"
    RECEIVED = "received"  # an incoming Twilio message
    REPLY = "reply"  # the bot's TwiML answer to an incoming message
