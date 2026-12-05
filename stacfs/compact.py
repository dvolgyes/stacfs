"""Canonical JSON text: sorted keys, no spaces."""

import json


def dumps(value: object) -> str:
    """Return the canonical JSON text of a value."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"))
