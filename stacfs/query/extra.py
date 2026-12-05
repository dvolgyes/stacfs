"""Validation of the object keys that the path form cannot express (§6.3)."""

from stacfs.compact import dumps
from stacfs.invalid import Invalid


def extra(key: str, value: object) -> tuple[tuple[str, str], ...] | Invalid:
    """Validate ``intersects``, ``query``, or ``fields``: a JSON object.

    The result is one ``(key, canonical JSON)`` pair.
    """
    if isinstance(value, dict):
        return ((key, dumps(value)),)
    return Invalid("must be a JSON object")
