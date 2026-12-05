"""The ``Content-Range`` header of a 206 or 416 reply (§8.2)."""

import re
from dataclasses import dataclass

_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+|\*)")
_UNSATISFIED = re.compile(r"bytes \*/(\d+)")


@dataclass(frozen=True)
class ContentRange:
    """The bytes a reply holds, and the object size when known.

    :ivar start: First byte offset.
    :ivar stop: Offset after the last byte; ``start`` for an unsatisfied range.
    :ivar total: The object size, or ``None`` for ``*``.
    """

    start: int
    stop: int
    total: int | None

    @staticmethod
    def parse(text: str | None) -> "ContentRange | None":
        """Parse ``bytes a-b/n``, ``bytes a-b/*``, or ``bytes */n``; else ``None``."""
        text = (text or "").strip()
        if found := _UNSATISFIED.fullmatch(text):
            size = int(found[1])
            return ContentRange(size, size, size)
        found = _RANGE.fullmatch(text)
        if found is None or int(found[2]) < int(found[1]):
            return None
        total = None if found[3] == "*" else int(found[3])
        return ContentRange(int(found[1]), int(found[2]) + 1, total)
