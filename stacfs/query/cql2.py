"""Validation of the ``filter`` key: CQL2 text or CQL2 JSON (§6.3)."""

from stacfs.compact import dumps
from stacfs.invalid import Invalid


def cql2(value: object) -> tuple[tuple[str, str], ...] | Invalid:
    """Validate a filter: a non-empty string is CQL2 text, an object CQL2 JSON.

    The result is one ``(language, text)`` pair.
    """
    if isinstance(value, str) and value.strip():
        return (("cql2-text", value.strip()),)
    if isinstance(value, dict) and value:
        return (("cql2-json", dumps(value)),)
    return Invalid("must be CQL2 text (a string) or CQL2 JSON (an object)")
