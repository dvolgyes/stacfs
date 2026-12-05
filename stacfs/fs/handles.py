"""Open file and directory handles (§10)."""

import itertools
import threading
from collections.abc import Iterator


class Handles[T]:
    """A thread-safe table of open handles.

    :ivar _lock: Guards ``_open``.
    :ivar _open: Handle number to its state.
    :ivar _next: Gives fresh handle numbers.
    """

    _lock: threading.Lock
    _open: dict[int, T]
    _next: Iterator[int]

    def __init__(self) -> None:
        """Create an empty table; handle numbers start at 1."""
        self._lock = threading.Lock()
        self._open = {}
        self._next = itertools.count(1)

    def add(self, state: T) -> int:
        """Store ``state`` and return its new handle number."""
        with self._lock:
            fh = next(self._next)
            self._open[fh] = state
        return fh

    def get(self, fh: int) -> T | None:
        """Return the state of ``fh``, or ``None`` when it is not open."""
        with self._lock:
            return self._open.get(fh)

    def set(self, fh: int, state: T) -> None:
        """Replace the state of the open handle ``fh``."""
        with self._lock:
            if fh in self._open:
                self._open[fh] = state

    def states(self) -> list[T]:
        """Return the states of all open handles."""
        with self._lock:
            return list(self._open.values())

    def drop(self, fh: int) -> T | None:
        """Close ``fh`` and return its state; ``None`` when it is not open."""
        with self._lock:
            return self._open.pop(fh, None)
