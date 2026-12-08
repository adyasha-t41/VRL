from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import alerts, health, hubs, kpis, messages, trucks
from app.config import settings
from app.database import create_db_and_tables


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Create database tables on startup."""
    create_db_and_tables()
    yield


app = FastAPI(title="VRL Control Tower", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(hubs.router)
app.include_router(trucks.router)
app.include_router(alerts.router)
app.include_router(kpis.router)
app.include_router(messages.router)
