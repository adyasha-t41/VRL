from sqlmodel import Session

from app import clock
from app.models import Alert
from app.models.enums import AlertStatus, DelayReason


class AlertNotFound(Exception):
    """No alert has that id."""


class AlertResolved(Exception):
    """The alert is already resolved, so it cannot be acknowledged."""


def acknowledge(session: Session, alert_id: int, reason: DelayReason | None = None) -> Alert:
    """Acknowledge an alert (first time only) and optionally record a reason.

    Never changes the escalation level or resolves the alert.
    """
    alert = session.get(Alert, alert_id)
    if alert is None:
        raise AlertNotFound(alert_id)
    if alert.status == AlertStatus.RESOLVED:
        raise AlertResolved(alert_id)
    if alert.status == AlertStatus.OPEN:
        alert.status = AlertStatus.ACKNOWLEDGED
        alert.acknowledged_at = clock.now()
    if reason is not None:
        alert.reason = reason
    session.add(alert)
    session.commit()
    session.refresh(alert)
    return alert
