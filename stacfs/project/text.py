"""The bytes of a projected file (§7)."""

import json


def text(value: object) -> bytes:
    """Return a file's content: a string raw, any other value as JSON, then a newline.

    Containers are indented JSON; ``NaN`` and infinities cannot occur because
    documents are parsed strictly.
    """
    if isinstance(value, str):
        body = value
    elif isinstance(value, dict | list):
        body = json.dumps(value, indent=2, ensure_ascii=False)
    else:
        body = json.dumps(value)
    return f"{body}\n".encode()
