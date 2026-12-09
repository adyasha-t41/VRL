from fastapi import APIRouter

from app.api.schemas import ConfigOut
from app.config import settings

router = APIRouter()


@router.get("/config", response_model=ConfigOut)
def get_config() -> ConfigOut:
    """The WhatsApp mode, so a client can hide mock-only controls. Nothing else is exposed."""
    return ConfigOut(whatsapp_mode=settings.whatsapp_mode)
