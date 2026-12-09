import logging
import threading
import time
from dataclasses import dataclass

from apscheduler.schedulers.background import BackgroundScheduler
from sqlmodel import Session, func, select

from app import clock
from app.api.schemas import SimStatusOut
from app.config import settings
from app.database import engine
from app.models import Truck
from app.services import notifier, poller, rules, sender, telegram_poller
from app.sim import simulator
from app.sim.seed import seed_database

logger = logging.getLogger(__name__)
SIM_JOB_ID = "sim_tick"

_scheduler: BackgroundScheduler | None = None
_scheduler_lock = threading.Lock()
_control_lock = threading.RLock()  # start, stop and reset take turns
TICK_LOCK = threading.Lock()  # held while a simulation tick runs; a tick never overlaps itself


@dataclass
class _SimState:
    running: bool = False
    factor: float | None = None  # None until set; then settings.sim_time_factor is used
    last_tick: float | None = None  # time.monotonic() of the previous tick


_state = _SimState()


def get_scheduler() -> BackgroundScheduler:
    """The one shared background scheduler, created and started on first use."""
    global _scheduler
    with _scheduler_lock:
        if _scheduler is None or not _scheduler.running:
            _scheduler = BackgroundScheduler(timezone="UTC")
            _scheduler.start()
        return _scheduler


def shutdown_scheduler() -> None:
    """Stop all jobs (the poller and the simulation) and forget the scheduler."""
    global _scheduler
    with _scheduler_lock:
        scheduler, _scheduler = _scheduler, None
    if scheduler is not None and scheduler.running:
        scheduler.shutdown(wait=False)
    _state.running = False


def reset_sim_state() -> None:
    """Forget the simulation's factor and timing (tests, and after a reset)."""
    _state.running, _state.factor, _state.last_tick = False, None, None


def _add_job(scheduler: BackgroundScheduler, func, seconds: int, args: list, job_id: str) -> None:
    """Add an interval job that never overlaps itself."""
    scheduler.add_job(
        func,
        "interval",
        seconds=seconds,
        args=args,
        id=job_id,
        max_instances=1,
        coalesce=True,
        replace_existing=True,
    )


def start_scheduler() -> BackgroundScheduler | None:
    """Start the jobs this mode needs at app startup (an inbound poller); None if there are none."""
    if settings.whatsapp_mode == "telegram":
        scheduler = get_scheduler()
        # a new poller remembers its start time, so older messages are ignored
        _add_job(
            scheduler,
            telegram_poller.poll_safely,
            settings.telegram_poll_seconds,
            [telegram_poller.TelegramPoller()],
            "poll_telegram",
        )
        logger.info("polling Telegram every %ss", settings.telegram_poll_seconds)
        return scheduler
    if settings.whatsapp_mode != "twilio" or settings.twilio_inbound != "poll":
        return None
    scheduler = get_scheduler()
    # messages from before this start are ignored
    args = [sender.make_client(), clock.now()]
    _add_job(scheduler, poller.poll_safely, settings.twilio_poll_seconds, args, "poll_inbound")
    logger.info("polling for incoming WhatsApp messages every %ss", settings.twilio_poll_seconds)
    return scheduler


# ---- the simulation ---------------------------------------------------------


def _factor() -> float:
    """The factor in use: the one given at start, else the configured default."""
    return _state.factor if _state.factor is not None else settings.sim_time_factor


def sim_status() -> SimStatusOut:
    """Whether the simulation runs, its factor, and the (simulated) time."""
    return SimStatusOut(running=_state.running, factor=_factor(), simulated_time=clock.now())


def run_sim_tick(real_elapsed_s: float) -> None:
    """One simulation step: pings, rules, then the notifier (mock, or telegram with auto notify)."""
    with Session(engine) as session:
        simulator.tick(session, real_elapsed_s, _factor())
        rules.evaluate(session)
        if settings.notifies_in_simulation():
            notifier.notify(session)


def sim_tick_job() -> None:
    """The scheduled job: skips if another tick is still running; errors never stop the schedule."""
    if not TICK_LOCK.acquire(blocking=False):
        logger.warning("sim tick skipped: the previous one is still running")
        return
    try:
        if not _state.running:
            return
        now = time.monotonic()
        elapsed = now - (_state.last_tick if _state.last_tick is not None else now)
        _state.last_tick = now
        run_sim_tick(elapsed)
    except Exception as exc:  # the next tick simply tries again
        logger.warning("sim tick failed: %s", type(exc).__name__)
    finally:
        TICK_LOCK.release()


def _catch_clock_up_to_data() -> None:
    """After a restart the data can be ahead of the clock; move the clock to the newest ping."""
    with Session(engine) as session:
        newest = session.exec(select(func.max(Truck.last_ping_at))).one()
    if newest is not None and newest > clock.now():
        clock.advance(newest - clock.now())


def start_sim(factor: float | None = None) -> SimStatusOut:
    """Start the simulation job; if it already runs, only the factor changes."""
    with _control_lock:
        if factor is not None:
            _state.factor = factor
        if not _state.running:
            _catch_clock_up_to_data()
            _state.last_tick = time.monotonic()
            _state.running = True
            get_scheduler().add_job(
                sim_tick_job,
                "interval",
                seconds=settings.sim_tick_seconds,
                id=SIM_JOB_ID,
                max_instances=1,
                coalesce=True,
                replace_existing=True,
            )
        return sim_status()


def _stop_job() -> None:
    """Stop the job and wait for a tick in progress; the clock offset stays."""
    _state.running = False
    if _scheduler is not None and _scheduler.get_job(SIM_JOB_ID):
        _scheduler.remove_job(SIM_JOB_ID)
    with TICK_LOCK:
        pass


def stop_sim() -> SimStatusOut:
    """Stop the simulation; the simulated time stays where it is."""
    with _control_lock:
        _stop_job()
        return sim_status()


def reset_sim() -> SimStatusOut:
    """Stop, reset the clock, and reseed so the database equals a fresh seed."""
    with _control_lock:
        _stop_job()
        with TICK_LOCK:
            clock.reset()
            with Session(engine) as session:
                seed_database(session, notify=True)
        reset_sim_state()
        return sim_status()
