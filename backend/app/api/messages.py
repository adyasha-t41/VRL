from fastapi import APIRouter, HTTPException

from app.api.deps import SessionDep
from app.api.schemas import IncomingIn, IncomingOut, MessageOut
from app.config import settings
from app.services import inbound, message_log

router = APIRouter()


def _clean_phone(phone: str) -> str:
    """Undo a '+' that a URL turned into a space, and trim."""
    phone = phone.strip()
    return phone if phone.startswith("+") or not phone.isdigit() else f"+{phone}"


@router.get("/messages", response_model=list[MessageOut])
def get_messages(
    session: SessionDep, alert_id: int | None = None, phone: str | None = None
) -> list[MessageOut]:
    """The WhatsApp message log, oldest first."""
    return message_log.list_messages(session, alert_id, _clean_phone(phone) if phone else None)


@router.post("/whatsapp/mock/incoming", response_model=IncomingOut)
def mock_incoming(body: IncomingIn, session: SessionDep) -> IncomingOut:
    """Pretend a person sent a WhatsApp message; mock mode only."""
    if settings.whatsapp_mode != "mock":
        raise HTTPException(status_code=404, detail="not found")
    reply = inbound.handle_incoming(session, _clean_phone(body.from_phone), body.body)
    return IncomingOut(reply=reply)
