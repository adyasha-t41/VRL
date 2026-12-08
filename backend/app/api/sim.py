from fastapi import APIRouter

from app.api.schemas import SimStartIn, SimStatusOut
from app.services import scheduler

router = APIRouter()


@router.post("/sim/start", response_model=SimStatusOut)
def start(body: SimStartIn | None = None) -> SimStatusOut:
    """Start the simulation; an optional factor speeds up time (1 = real time)."""
    return scheduler.start_sim(body.factor if body else None)


@router.post("/sim/stop", response_model=SimStatusOut)
def stop() -> SimStatusOut:
    """Stop the simulation; simulated time stays where it is."""
    return scheduler.stop_sim()


@router.post("/sim/reset", response_model=SimStatusOut)
def reset() -> SimStatusOut:
    """Stop, reset the clock and reseed the database to the demo data."""
    return scheduler.reset_sim()


@router.get("/sim/status", response_model=SimStatusOut)
def status() -> SimStatusOut:
    """Whether the simulation runs, its factor, and the simulated time."""
    return scheduler.sim_status()
