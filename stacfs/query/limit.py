"""Validation of the ``limit`` key (§6.3)."""

from stacfs.invalid import Invalid

MAX = 1_000_000_000


def limit(value: object) -> int | Invalid:
    """Validate an integer from 1 to ``MAX``."""
    if isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= MAX:
        return value
    return Invalid(f"must be an integer from 1 to {MAX}")
