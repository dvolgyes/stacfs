"""Served JSON with every ``href`` redacted (§8.6)."""

from stacfs.net.redact import redact


def redacted(value: object, *, key: str = "") -> object:
    """Return a copy of ``value`` whose ``href`` strings, at any depth, are redacted.

    Args:
        value: A JSON value.
        key: The key that holds ``value``; a string under ``href`` is redacted.

    Returns:
        The redacted copy.
    """
    if key == "href" and isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: redacted(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [redacted(v) for v in value]
    return value
