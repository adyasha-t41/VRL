from datetime import timedelta

from sqlmodel import Session, col, select

from app import clock
from app.database import engine
from app.models import Alert, Hub, Message, Truck
from app.models.enums import AlertStatus, AlertType
from app.services.inbound import handle_incoming
from app.services.notifier import NotifyResult, notify
from app.services.rules import RuleResult, evaluate
from app.sim.seed import seed_database

# Planted demo trucks
MH, KA25, KA22, KA01 = "MH12AB1234", "KA25CD5678", "KA22EF9012", "KA01JK7788"
HELD, DELAYED = AlertType.HELD_AT_HUB, AlertType.DEPARTURE_DELAYED
READY, STOPPED, OFFLINE = (
    AlertType.READY_NOT_DISPATCHED,
    AlertType.STOPPED_ON_ROUTE,
    AlertType.GPS_OFFLINE,
)
FIVE = [(MH, HELD), (KA25, HELD), (KA25, DELAYED), (KA22, READY), (KA01, STOPPED)]
UNRESOLVED = (AlertStatus.OPEN, AlertStatus.ACKNOWLEDGED)


def advance(**kwargs: float) -> None:
    """Move the test clock forward, e.g. advance(hours=2, minutes=1)."""
    clock.advance(timedelta(**kwargs))


def run_rules() -> RuleResult:
    """Run the rules once in a fresh session."""
    with Session(engine) as session:
        return evaluate(session)


def refresh_pings() -> None:
    """Give every truck a fresh ping, as a live GPS feed would."""
    with Session(engine) as session:
        for truck in session.exec(select(Truck)):
            truck.last_ping_at = clock.now()
        session.commit()


def unresolved(session: Session) -> dict[tuple[str, AlertType], Alert]:
    """Unresolved alerts keyed by (truck_no, type)."""
    return {(a.truck_no, a.type): a for a in session.exec(select(Alert)) if a.status in UNRESOLVED}


def alert_ids() -> dict[tuple[str, AlertType], int]:
    """Ids of the five planted alerts."""
    with Session(engine) as session:
        found = unresolved(session)
        return {key: found[key].id for key in FIVE}


def get_alert(alert_id: int) -> Alert:
    """Load an alert as a detached snapshot."""
    with Session(engine) as session:
        return session.get(Alert, alert_id)


def levels(ids: dict) -> list[int]:
    """Escalation levels of the given alerts, in order."""
    return [get_alert(i).escalation_level for i in ids.values()]


def update(model: type, pk: object, **fields: object) -> None:
    """Set fields on one row."""
    with Session(engine) as session:
        row = session.get(model, pk)
        for name, value in fields.items():
            setattr(row, name, value)
        session.commit()


def run_notify() -> NotifyResult:
    """Run the notifier once in a fresh session."""
    with Session(engine) as session:
        return notify(session)


def reseed(notify_now: bool = False) -> None:
    """Reseed the temp database, e.g. after changing a setting."""
    clock.reset()
    with Session(engine) as session:
        seed_database(session, notify=notify_now)


def messages_for(alert_id: int | None = None, phone: str | None = None) -> list[Message]:
    """Logged messages, oldest first, optionally for one alert or phone."""
    with Session(engine) as session:
        query = select(Message).order_by(col(Message.created_at), col(Message.id))
        if alert_id is not None:
            query = query.where(Message.alert_id == alert_id)
        if phone is not None:
            query = query.where(Message.phone == phone)
        return list(session.exec(query))


def hub_phone(name: str) -> str:
    """The manager phone of a hub."""
    with Session(engine) as session:
        return session.exec(select(Hub).where(Hub.name == name)).one().manager_phone


def reply(phone: str, text: str) -> str:
    """Send a message to the bot and return its reply."""
    with Session(engine) as session:
        return handle_incoming(session, phone, text)
