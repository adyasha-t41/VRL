import os
import shutil
import tempfile

import pytest

# Point the app at a temp database BEFORE app.config is imported.
# Environment variables beat .env, so tests never touch vrl.db.
_TMP = tempfile.mkdtemp(prefix="vrl-tests-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
# Pin settings a developer's .env could change.
os.environ.update(
    WHATSAPP_MODE="mock",
    DEMO_PHONE="",
    FLEET_MANAGER_PHONE="+911111111111",
    DIRECTOR_PHONE="+912222222222",
)

from fastapi.testclient import TestClient
from sqlmodel import Session

from app import clock
from app.config import settings
from app.database import create_db_and_tables, engine
from app.main import app
from app.sim.seed import seed_database

if _TMP not in settings.database_url:
    raise RuntimeError(f"Tests must use the temp database, got {settings.database_url}")


@pytest.fixture(autouse=True)
def fresh_db():
    """Reset the clock and reseed the temp database before every test."""
    clock.reset()
    create_db_and_tables()
    with Session(engine) as session:
        seed_database(session, notify=False)
    yield
    clock.reset()


@pytest.fixture
def client():
    """A TestClient with the app's startup run."""
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="session", autouse=True)
def cleanup_temp_db():
    """Remove the temp database folder when the run ends."""
    yield
    engine.dispose()
    shutil.rmtree(_TMP, ignore_errors=True)
