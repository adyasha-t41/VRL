from datetime import UTC, datetime, timedelta

_offset = timedelta()


def now() -> datetime:
    """Current UTC time plus any test offset."""
    return datetime.now(UTC) + _offset


def advance(delta: timedelta) -> None:
    """Move the clock forward; for tests only, the offset lives in this process."""
    global _offset
    _offset += delta


def reset() -> None:
    """Clear the offset."""
    global _offset
    _offset = timedelta()
