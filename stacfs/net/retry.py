"""The wait before a retry, with ``Retry-After`` (§9.4)."""

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

RETRY = frozenset({408, 429, 500, 502, 503, 504})
MARGIN = 1.0


def wait(
    attempt: int, after: str | None, *, limit: float, now: datetime
) -> float | None:
    """Return the seconds to wait before retry ``attempt``, or ``None`` to fail now.

    ``Retry-After`` in seconds or as an HTTP date replaces the exponential
    backoff, plus :data:`MARGIN`, so the retry comes after the server's
    limit has reset; a value above ``limit`` fails at once instead of
    blocking a FUSE call. A malformed value is ignored.

    Args:
        attempt: The retry number, from 1.
        after: The ``Retry-After`` header, if any.
        limit: The longest wait allowed, in seconds.
        now: The current time, aware.

    Returns:
        The wait in seconds, or ``None`` when the server asks for longer than ``limit``.
    """
    backoff = min(0.5 * 2 ** (attempt - 1), limit)
    if after is None:
        return backoff
    text = after.strip()
    if text.isdigit():
        seconds = float(text)
    else:
        try:
            when = parsedate_to_datetime(text)
        except (TypeError, ValueError):
            return backoff
        if when.tzinfo is None:
            when = when.replace(tzinfo=UTC)
        seconds = max((when - now).total_seconds(), 0.0)
    return None if seconds > limit else seconds + MARGIN
