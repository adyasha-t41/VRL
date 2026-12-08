from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import clock
from app.config import settings
from app.database import engine
from app.main import app
from app.models import Alert, Consignment, Driver, Event, Hub, Message, Ping, Truck
from app.services import scheduler
from tests.helpers import advance, reseed, update


@pytest.fixture(autouse=True)
def slow_job(monkeypatch):
    """The scheduled job would fire after an hour, so no test ever waits for it."""
    monkeypatch.setattr(settings, "sim_tick_seconds", 3600)


def _kpis(client) -> dict:
    data = client.get("/kpis").json()
    data.pop("as_of")
    return data


def _job():
    return scheduler.get_scheduler().get_job(scheduler.SIM_JOB_ID)


def snapshot() -> dict[str, list[str]]:
    """Every row of every table, as comparable text."""
    with Session(engine) as session:
        return {
            model.__tablename__: sorted(
                repr(sorted(row.model_dump().items())) for row in session.exec(select(model))
            )
            for model in (Hub, Driver, Truck, Consignment, Ping, Event, Alert, Message)
        }


# ---- start, stop, status ------------------------------------------------------------


def test_the_simulation_is_not_running_at_app_startup(client):
    status = client.get("/sim/status").json()
    assert status["running"] is False and status["factor"] == settings.sim_time_factor
    assert scheduler._scheduler is None  # nothing was even created


def test_status_has_the_fields_the_frontend_needs(client):
    status = client.get("/sim/status").json()
    assert set(status) == {"running", "factor", "simulated_time"}
    assert status["simulated_time"].endswith("Z")


def test_start_runs_the_job_and_stop_removes_it(client):
    started = client.post("/sim/start").json()
    assert (started["running"], started["factor"]) == (True, 1.0)
    job = _job()
    assert (job.max_instances, job.coalesce) == (1, True)
    assert job.trigger.interval == timedelta(seconds=3600)
    stopped = client.post("/sim/stop").json()
    assert stopped["running"] is False and _job() is None
    assert client.get("/sim/status").json()["running"] is False


def test_start_takes_an_optional_factor_and_remembers_it(client):
    assert client.post("/sim/start", json={"factor": 60}).json()["factor"] == 60
    assert client.get("/sim/status").json()["factor"] == 60
    client.post("/sim/stop")
    assert client.get("/sim/status").json()["factor"] == 60  # kept while stopped


def test_starting_twice_only_changes_the_factor_and_keeps_one_job(client):
    client.post("/sim/start", json={"factor": 10})
    again = client.post("/sim/start", json={"factor": 120}).json()
    assert (again["running"], again["factor"]) == (True, 120)
    assert len(scheduler.get_scheduler().get_jobs()) == 1


def test_a_bad_factor_is_422(client):
    for factor in (0, 0.5, 1001, "fast"):
        assert client.post("/sim/start", json={"factor": factor}).status_code == 422
    assert client.get("/sim/status").json()["running"] is False


def test_stop_without_start_is_harmless(client):
    assert client.post("/sim/stop").json()["running"] is False


def test_stopping_keeps_the_simulated_time_where_it_is(client):
    client.post("/sim/start")
    advance(hours=3)
    offset = clock._offset
    stopped = client.post("/sim/stop").json()
    assert clock._offset == offset  # going back in time would put pings in the future
    ahead = datetime.fromisoformat(stopped["simulated_time"]) - datetime.now(UTC)
    assert ahead >= timedelta(hours=3) - timedelta(seconds=5)


def test_the_app_shutting_down_stops_the_job():
    with TestClient(app) as client:
        client.post("/sim/start")
        assert _job() is not None
    assert scheduler._scheduler is None and scheduler._state.running is False


def test_start_moves_the_clock_up_to_data_that_is_ahead_of_it(client):
    ahead = clock.now() + timedelta(hours=2)
    update(Truck, "KA01AB2101", last_ping_at=ahead)
    client.post("/sim/start")
    assert clock.now() >= ahead


# ---- KPIs and the seeded story ---------------------------------------------------------


def test_right_after_start_the_kpis_still_equal_the_seeded_values(client):
    before = _kpis(client)
    assert (before["idle_trucks"], before["open_alerts"]) == (2, 5)
    client.post("/sim/start", json={"factor": 60})
    assert _kpis(client) == before
    scheduler.run_sim_tick(0.0)  # the first tick, with no time passed, changes nothing either
    assert _kpis(client) == before


# ---- reset ------------------------------------------------------------------------------


def test_reset_stops_the_job_resets_the_clock_and_equals_a_fresh_seed(client, monkeypatch):
    fixed = clock.now()
    monkeypatch.setattr(clock, "now", lambda: fixed + clock._offset)  # exact comparison
    reseed(notify_now=True)
    fresh = snapshot()
    client.post("/sim/start", json={"factor": 60})
    for _ in range(12):
        advance(minutes=10)
        scheduler.run_sim_tick(0.0)
    assert snapshot() != fresh  # the run really changed things
    reset = client.post("/sim/reset").json()
    assert reset["running"] is False and reset["factor"] == settings.sim_time_factor
    assert clock._offset == timedelta(0) and _job() is None
    assert snapshot() == fresh


def test_reset_works_when_the_simulation_was_never_started(client):
    assert client.post("/sim/reset").json()["running"] is False
    assert _kpis(client)["open_alerts"] == 5


# ---- the job ----------------------------------------------------------------------------


def test_a_tick_never_overlaps_another(monkeypatch):
    calls = []
    monkeypatch.setattr(scheduler, "run_sim_tick", lambda elapsed: calls.append(elapsed))
    scheduler._state.running = True
    assert scheduler.TICK_LOCK.acquire(blocking=False)  # a tick is "in progress"
    try:
        scheduler.sim_tick_job()
    finally:
        scheduler.TICK_LOCK.release()
    assert calls == []
    scheduler.sim_tick_job()
    assert len(calls) == 1


def test_the_job_does_nothing_when_the_simulation_is_stopped(monkeypatch):
    calls = []
    monkeypatch.setattr(scheduler, "run_sim_tick", lambda elapsed: calls.append(elapsed))
    scheduler.sim_tick_job()
    assert calls == []


def test_a_failing_tick_is_logged_and_the_next_one_still_runs(monkeypatch, caplog):
    results = iter([RuntimeError("boom with a secret"), None])

    def tick(_elapsed):
        outcome = next(results)
        if outcome:
            raise outcome

    monkeypatch.setattr(scheduler, "run_sim_tick", tick)
    scheduler._state.running = True
    scheduler.sim_tick_job()
    assert scheduler.TICK_LOCK.acquire(blocking=False)  # released even after the error
    scheduler.TICK_LOCK.release()
    scheduler.sim_tick_job()
    assert "RuntimeError" in caplog.text and "secret" not in caplog.text


def test_the_job_passes_the_real_seconds_since_the_last_tick(monkeypatch):
    seen = []
    monkeypatch.setattr(scheduler, "run_sim_tick", lambda elapsed: seen.append(elapsed))
    times = iter([100.0, 107.5])
    monkeypatch.setattr(scheduler.time, "monotonic", lambda: next(times))
    scheduler.start_sim()  # takes the first reading as the start
    scheduler.sim_tick_job()
    assert seen == [7.5]


def test_the_simulation_job_and_the_poller_can_share_one_scheduler(client, monkeypatch):
    monkeypatch.setattr(settings, "whatsapp_mode", "twilio")
    monkeypatch.setattr(settings, "twilio_inbound", "poll")
    monkeypatch.setattr(settings, "twilio_poll_seconds", 3600)
    scheduler.start_scheduler()
    client.post("/sim/start")
    assert {j.id for j in scheduler.get_scheduler().get_jobs()} == {"poll_inbound", "sim_tick"}
    client.post("/sim/stop")
    assert {j.id for j in scheduler.get_scheduler().get_jobs()} == {"poll_inbound"}
