"""Percent-encoding of a catalog name, before shortening (§4.2)."""

import re
from types import MappingProxyType

KEEP = 200
_ANYWHERE = MappingProxyType({"%": "%25", "/": "%2F", "\0": "%00"})
_LEADING = MappingProxyType({".": "%2E", "?": "%3F", "@": "%40"})
_TAIL = re.compile(r"~[0-9a-f]{16}\Z")


def plain(name: str) -> str:
    """Return the file name of a catalog name before shortening.

    ``%``, ``/``, and NUL are percent-encoded everywhere; ``.``, ``?``, and ``@``
    only at the start. A long name that ends like a shortened name gets ``%7E``
    for its ``~``, so the two forms never meet.
    """
    text = "".join(_ANYWHERE.get(c, c) for c in name)
    if text[:1] in _LEADING:
        text = _LEADING[text[0]] + text[1:]
    if len(text.encode()) >= KEEP + 14 and _TAIL.search(text):
        text = f"{text[:-17]}%7E{text[-16:]}"
    return text
