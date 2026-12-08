from datetime import UTC, datetime


def now() -> datetime:
    """Current UTC time; swap here later for simulated time."""
    return datetime.now(UTC)
