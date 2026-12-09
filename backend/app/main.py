from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    alerts,
    health,
    hubs,
    kpis,
    messages,
    mode,
    pings,
    sim,
    trucks,
    whatsapp,
)
from app.config import settings
from app.database import create_db_and_tables
from app.services.scheduler import shutdown_scheduler, start_scheduler
from app.services.sender import validate_telegram_config, validate_twilio_config


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Check the channel's settings, create tables and start its inbound poller (if any)."""
    if settings.whatsapp_mode == "twilio":
        validate_twilio_config()
    elif settings.whatsapp_mode == "telegram":
        validate_telegram_config()
    create_db_and_tables()
    start_scheduler()
    yield
    shutdown_scheduler()


app = FastAPI(title="VRL Control Tower", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(mode.router)
app.include_router(hubs.router)
app.include_router(trucks.router)
app.include_router(alerts.router)
app.include_router(kpis.router)
app.include_router(messages.router)
app.include_router(whatsapp.router)
app.include_router(pings.router)
app.include_router(sim.router)
