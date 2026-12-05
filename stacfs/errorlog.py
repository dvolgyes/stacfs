"""The last errors of the mount, for ``/.stac/errors.log`` (§12, D12)."""

import threading
import time
from collections import deque

from stacfs.clean import clean


class ErrorLog:
    """A bounded, thread-safe log of recent errors.

    :ivar _lines: Entries ``(unix time, path, message)``, oldest first.
    :ivar _lock: Guards ``_lines``.
    """

    _lines: deque[tuple[float, str, str]]
    _lock: threading.Lock

    def __init__(self, *, size: int = 100) -> None:
        """Create an empty log.

        Args:
            size: Number of entries kept; the oldest goes first.
        """
        self._lines = deque(maxlen=size)
        self._lock = threading.Lock()

    def add(self, path: str, message: str) -> None:
        """Record an error.

        Args:
            path: Mount path or subject of the error.
            message: The reason; must not contain secrets or signed URLs.
        """
        line = (time.time(), clean(path), clean(message))
        with self._lock:
            self._lines.append(line)

    def text(self) -> str:
        """Return the log as ``time<TAB>path<TAB>message`` lines, oldest first."""
        with self._lock:
            lines = list(self._lines)
        return "".join(
            f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(at))}\t{path}\t{text}\n"
            for at, path, text in lines
        )
