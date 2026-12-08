from sqlmodel import Session, col, select

from app.api.schemas import MessageOut
from app.models import Message


def list_messages(
    session: Session, alert_id: int | None = None, phone: str | None = None
) -> list[MessageOut]:
    """Messages oldest first, so a chat panel reads top to bottom."""
    query = select(Message).order_by(col(Message.created_at), col(Message.id))
    if alert_id is not None:
        query = query.where(Message.alert_id == alert_id)
    if phone is not None:
        query = query.where(Message.phone == phone)
    return [MessageOut.model_validate(m, from_attributes=True) for m in session.exec(query)]
