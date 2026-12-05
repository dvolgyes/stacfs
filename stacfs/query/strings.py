"""Validation of the ``collections`` and ``ids`` keys (§6.3)."""

from stacfs.invalid import Invalid


def strings(value: object) -> frozenset[str] | Invalid:
    """Validate a list of non-empty strings; the empty list matches nothing."""
    if isinstance(value, list) and all(isinstance(x, str) and x for x in value):
        return frozenset(value)
    return Invalid("must be a list of non-empty strings")
