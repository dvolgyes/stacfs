"""Decoding of file names, with the long names that were listed (§4.2)."""

import threading
from urllib.parse import unquote

from stacfs.names.encode import encode
from stacfs.names.plain import plain


class Names:
    """A thread-safe decoder that remembers the shortened names it listed.

    :ivar _long: Shortened file name to catalog name, oldest first.
    :ivar _lock: Guards ``_long``.
    :ivar _size: Number of remembered shortened names.
    """

    _long: dict[str, str]
    _lock: threading.Lock
    _size: int

    def __init__(self, *, size: int = 100_000) -> None:
        """Create an empty registry.

        Args:
            size: Number of remembered shortened names; the oldest goes first.
        """
        self._long = {}
        self._lock = threading.Lock()
        self._size = size

    def name(self, original: str) -> str:
        """Encode a name for a listing, and remember it when it was shortened."""
        text = encode(original)
        if text != plain(original):
            with self._lock:
                self._long.pop(text, None)
                self._long[text] = original
                while len(self._long) > self._size:
                    self._long.pop(next(iter(self._long)))
        return text

    def decode(self, text: str) -> str | None:
        """Return the catalog name of a file name, or ``None`` when none has it.

        Only the canonical encoding decodes; a shortened name decodes only after
        it was listed.
        """
        with self._lock:
            original = self._long.get(text)
        if original is not None:
            return original
        name = unquote(text) if "%" in text else text
        return name if name and encode(name) == text else None
