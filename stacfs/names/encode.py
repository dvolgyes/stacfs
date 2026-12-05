"""File names of catalog names, shortened to the POSIX limit (§4.2)."""

import hashlib

from stacfs.names.plain import KEEP, plain

LIMIT = 255


def encode(name: str) -> str:
    """Return the file name of a catalog name.

    A name above 255 bytes keeps its first 200 bytes and gets ``~`` and 16 hex
    digits of the SHA-256 of the name. The empty name stays empty; callers do
    not list it.
    """
    text = plain(name)
    raw = text.encode()
    if len(raw) <= LIMIT:
        return text
    head = raw[:KEEP].decode(errors="ignore")
    return f"{head}~{hashlib.sha256(name.encode()).hexdigest()[:16]}"
