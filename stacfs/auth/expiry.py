"""Token expiry times from server text (D21)."""

from datetime import datetime


def expiry(text: object) -> float | None:
    """Return the POSIX time of an ISO 8601 expiry with a time zone, else ``None``."""
    if not isinstance(text, str):
        return None
    try:
        when = datetime.fromisoformat(text)
    except ValueError:
        return None
    return None if when.tzinfo is None else when.timestamp()
