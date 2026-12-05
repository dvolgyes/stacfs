"""Strict JSON decoding: the standard grammar, without NaN and Infinity."""

import json


def loads(data: str | bytes) -> object:
    """Decode JSON; ``ValueError`` reports text that is not strict JSON.

    ``NaN``, ``Infinity``, and ``-Infinity`` are not JSON.
    """
    return json.loads(data, parse_constant=_refuse)


def _refuse(text: str) -> object:
    raise ValueError(f"{text} is not JSON")
