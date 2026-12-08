from urllib.parse import parse_qsl

from fastapi import APIRouter, HTTPException, Request, Response
from twilio.request_validator import RequestValidator
from twilio.twiml.messaging_response import MessagingResponse

from app.api.deps import SessionDep
from app.config import settings
from app.services import inbound
from app.services.sender import plain_phone

router = APIRouter()


def _signed_url(request: Request) -> str:
    """The public URL Twilio signed: the ngrok base plus this request's path and query."""
    url = settings.public_base_url.rstrip("/") + request.url.path
    return f"{url}?{request.url.query}" if request.url.query else url


def _signature_ok(request: Request, params: dict[str, str]) -> bool:
    """True if X-Twilio-Signature matches the URL and form fields."""
    signature = request.headers.get("X-Twilio-Signature", "")
    validator = RequestValidator(settings.twilio_auth_token)
    return validator.validate(_signed_url(request), params, signature)


@router.post("/whatsapp/webhook")
async def twilio_webhook(request: Request, session: SessionDep) -> Response:
    """Twilio calls this with each incoming WhatsApp message; answers with TwiML."""
    if settings.whatsapp_mode != "twilio":
        raise HTTPException(status_code=404, detail="not found")
    params = dict(parse_qsl((await request.body()).decode(), keep_blank_values=True))
    if settings.twilio_validate_signature and not _signature_ok(request, params):
        raise HTTPException(status_code=403, detail="invalid signature")
    if not params.get("From") or not params.get("MessageSid"):
        raise HTTPException(status_code=400, detail="From and MessageSid are required")
    quoted = params.get("OriginalRepliedMessageSid")
    reply = inbound.handle_incoming(
        session,
        plain_phone(params["From"]),
        params.get("Body", ""),
        quoted_alert_id=inbound.alert_for_sid(session, quoted) if quoted else None,
        sid=params["MessageSid"],
    )
    twiml = MessagingResponse()
    twiml.message(reply)
    return Response(content=str(twiml), media_type="application/xml")
