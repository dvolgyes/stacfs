"""The token that a credential command prints (§9.2)."""

import json
import math
import re

from stacfs.auth.issued import Issued
from stacfs.invalid import Invalid

LARGEST = 65536
_VISIBLE = re.compile(r"[\x21-\x7e]+")


def printed(out: bytes) -> Issued | Invalid:
    """Return the token of a command's standard output.

    Surrounding whitespace is removed first. Output that then starts with
    ``{`` is a JSON object with a string ``token`` and an optional positive
    ``expires_in`` in seconds; other keys are ignored. Any other output is
    the token itself. A token is visible ASCII only, so it cannot end a
    header line. Refusals never quote the output.

    Args:
        out: The standard output, as bytes.

    Returns:
        The token, or why the output is refused.
    """
    if len(out) > LARGEST:
        return Invalid(f"output longer than {LARGEST} bytes")
    try:
        text = out.decode().strip()
    except UnicodeDecodeError:
        return Invalid("output is not UTF-8")
    if not text.startswith("{"):
        return _checked(Issued(text))
    try:
        doc = json.loads(text)
    except ValueError:
        doc = None
    return _json(doc)


def _json(doc: object) -> Issued | Invalid:
    if not isinstance(doc, dict):
        return Invalid("output starts with '{' but is not a JSON object")
    token, life = doc.get("token"), doc.get("expires_in")
    if not isinstance(token, str):
        return Invalid("JSON output without a string 'token'")
    if life is None:
        return _checked(Issued(token))
    if (
        isinstance(life, bool)
        or not isinstance(life, int | float)
        or not math.isfinite(life)
        or life <= 0
    ):
        return Invalid("'expires_in' is not a positive number of seconds")
    return _checked(Issued(token, float(life)))


def _checked(found: Issued) -> Issued | Invalid:
    if not _VISIBLE.fullmatch(found.value):
        return Invalid(
            "the token is empty or holds characters other than visible ASCII"
        )
    return found
