"""RFC 3339 time stamps in UTC."""

from datetime import UTC, datetime


def stamp(value: datetime) -> str:
    """Format an aware instant as RFC 3339 in UTC with ``Z``."""
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
