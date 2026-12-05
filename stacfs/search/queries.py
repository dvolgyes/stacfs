"""The registry of written-form query directories of a mount (§6.2, §6.3)."""

import threading
import time
from collections.abc import Callable
from typing import Literal

from stacfs.search.written import Written

type Added = Literal["added", "exists", "full"]
type Dir = tuple[str, ...]


class Queries:
    """Registered written-form query directories, kept in memory until unmount.

    A directory is named by the segments of its path; its parent lists it
    with the segment that ``mkdir`` used.

    Each registration and commit gets a stamp later than all earlier ones,
    also within one clock tick: files below the directory report it as their
    modification time, so that the kernel drops their cached pages (§11).

    :ivar _lock: Guards ``_dirs`` and ``_last``.
    :ivar _dirs: Directory to its state, in registration order.
    :ivar _most: Most registered directories (``max_query_dirs``).
    :ivar _clock: Nanoseconds since the epoch, for stamps.
    :ivar _last: The latest stamp given.
    """

    _lock: threading.Lock
    _dirs: dict[Dir, Written]
    _most: int
    _clock: Callable[[], int]
    _last: int

    def __init__(self, *, most: int, clock: Callable[[], int] = time.time_ns) -> None:
        """Create an empty registry.

        Args:
            most: Most registered directories.
            clock: Nanoseconds since the epoch, for stamps.
        """
        self._lock = threading.Lock()
        self._dirs = {}
        self._most = most
        self._clock = clock
        self._last = 0

    def add(self, path: Dir) -> Added:
        """Register a directory without a filter; ``full`` above the limit."""
        with self._lock:
            if path in self._dirs:
                return "exists"
            if len(self._dirs) >= self._most:
                return "full"
            self._dirs[path] = Written(None, self._tick())
            return "added"

    def remove(self, path: Dir) -> bool:
        """Remove a directory and every directory below it; false when not registered."""
        with self._lock:
            if path not in self._dirs:
                return False
            for found in [d for d in self._dirs if d[: len(path)] == path]:
                del self._dirs[found]
            return True

    def find(self, path: Dir) -> Written | None:
        """Return the state of a directory, or ``None`` when it is not registered."""
        with self._lock:
            return self._dirs.get(path)

    def commit(self, path: Dir, data: bytes | None) -> bool:
        """Store the filter bytes of a directory; ``None`` clears them.

        Args:
            path: The raw path segments of the directory.
            data: The written bytes.

        Returns:
            Whether the directory is registered; nothing is stored otherwise.
        """
        with self._lock:
            if path not in self._dirs:
                return False
            self._dirs[path] = Written(data, self._tick())
            return True

    def children(self, container: Dir) -> list[str]:
        """Return the segments of the directories registered in ``container``."""
        with self._lock:
            return [d[-1] for d in self._dirs if d[:-1] == container]

    def below(self, path: Dir) -> list[Dir]:
        """Return the registered directories at or below ``path``, in registration order."""
        with self._lock:
            return [d for d in self._dirs if d[: len(path)] == path]

    def stamp(self, path: Dir) -> int:
        """Return the latest stamp of the registered directories on ``path``; 0 for none."""
        with self._lock:
            return max(
                (w.stamp for d, w in self._dirs.items() if path[: len(d)] == d),
                default=0,
            )

    def _tick(self) -> int:
        self._last = max(self._clock(), self._last + 1)
        return self._last
