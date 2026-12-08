from fastapi import APIRouter, HTTPException

from app import clock
from app.api.deps import SessionDep
from app.api.schemas import AckRequest, AlertOut
from app.models.enums import AlertStatus
from app.services import alert_actions, fleet

router = APIRouter()


@router.get("/alerts", response_model=list[AlertOut])
def get_alerts(
    session: SessionDep, status: AlertStatus | None = None, hub_id: int | None = None
) -> list[AlertOut]:
    """Alerts newest first, optionally by status or hub."""
    return fleet.list_alerts(session, clock.now(), status, hub_id)


@router.post("/alerts/{alert_id}/ack", response_model=AlertOut)
def ack_alert(alert_id: int, session: SessionDep, body: AckRequest | None = None) -> AlertOut:
    """Acknowledge an alert, optionally recording the delay reason."""
    try:
        alert = alert_actions.acknowledge(session, alert_id, body.reason if body else None)
    except alert_actions.AlertNotFound:
        raise HTTPException(status_code=404, detail="alert not found") from None
    except alert_actions.AlertResolved:
        raise HTTPException(status_code=409, detail="alert is already resolved") from None
    return fleet.alert_to_out(session, alert, clock.now())
