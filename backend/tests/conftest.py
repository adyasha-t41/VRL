import os
import shutil
import tempfile

import pytest
from pydantic import SecretStr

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
    TELEGRAM_BOT_TOKEN="",
    TELEGRAM_DEMO_CHAT_ID="",
    TELEGRAM_FLEET_MANAGER_CHAT_ID="",
    TELEGRAM_DIRECTOR_CHAT_ID="",
    TELEGRAM_HUB_CHAT_IDS="{}",
    TELEGRAM_AUTO_NOTIFY="false",
)

from fastapi.testclient import TestClient
from sqlmodel import Session

from app import clock
from app.config import settings
from app.database import create_db_and_tables, engine
from app.main import app
from app.services import scheduler, sender, telegram_api
from app.sim import poll as poll_cli
from app.sim.seed import seed_database
from tests.telegram_helpers import CHAT, SECRET, FakeTelegram
from tests.twilio_helpers import FakeTwilioClient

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


@pytest.fixture(autouse=True)
def no_real_twilio(monkeypatch):
    """A real Twilio client can never be built in tests; code gets a fake that does no network."""
    monkeypatch.setattr(sender, "make_client", lambda: FakeTwilioClient())
    monkeypatch.setattr(poll_cli, "make_client", lambda: FakeTwilioClient())


@pytest.fixture(autouse=True)
def no_real_telegram(monkeypatch):
    """No test can reach the real Telegram API; a test that needs a fake installs its own."""

    def blocked(method, params=None):
        raise AssertionError(f"a test tried a real Telegram call: {method}")

    monkeypatch.setattr(telegram_api, "call", blocked)


@pytest.fixture(autouse=True)
def clean_scheduler():
    """No background job or simulation state survives a test."""
    yield
    scheduler.shutdown_scheduler()
    scheduler.reset_sim_state()


@pytest.fixture
def twilio_mode(monkeypatch):
    """Switch settings to twilio mode with fake credentials (sending needs a fake client)."""
    for name, value in {
        "whatsapp_mode": "twilio",
        "twilio_inbound": "webhook",  # so a test's app startup never starts a poller
        "twilio_account_sid": "ACtest",
        "twilio_auth_token": "tok-secret-123",
        "twilio_whatsapp_from": "whatsapp:+14155238886",
        "public_base_url": "https://demo.ngrok-free.dev",
        "twilio_validate_signature": True,
    }.items():
        monkeypatch.setattr(settings, name, value)


@pytest.fixture
def telegram_mode(monkeypatch):
    """Telegram mode with a fake Bot API and one demo chat for every role; returns the fake."""
    for name, value in {
        "whatsapp_mode": "telegram",
        "telegram_bot_token": SecretStr(SECRET),
        "telegram_demo_chat_id": CHAT,
        "telegram_auto_notify": False,
        "telegram_poll_seconds": 3600,  # so an app started by a test never polls on its own
    }.items():
        monkeypatch.setattr(settings, name, value)
    fake = FakeTelegram()
    monkeypatch.setattr(telegram_api, "call", fake)
    return fake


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
