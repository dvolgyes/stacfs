"""The request slots of one host, with normal requests before background ones (§9.4)."""

import threading
from collections.abc import Generator
from contextlib import contextmanager


class Gate:
    """At most ``slots`` requests at once; a background request waits while a normal one waits.

    :ivar _cond: Guards the counters and wakes waiters.
    :ivar _free: Free slots.
    :ivar _urgent: Normal requests that wait for a slot.
    :ivar _queued: All requests that wait for a slot.
    """

    _cond: threading.Condition
    _free: int
    _urgent: int
    _queued: int

    def __init__(self, slots: int) -> None:
        """Create a gate with ``slots`` free slots."""
        self._cond = threading.Condition()
        self._free = slots
        self._urgent = 0
        self._queued = 0

    @contextmanager
    def held(self, *, background: bool = False) -> Generator[None]:
        """Hold one slot for the body of the ``with`` statement.

        Args:
            background: Wait while a normal request waits, so a prefetch
                never delays a read that a caller waits for.
        """
        with self._cond:
            self._queued += 1
            self._urgent += not background
            self._cond.wait_for(
                lambda: self._free > 0 and (not background or not self._urgent)
            )
            self._queued -= 1
            self._urgent -= not background
            self._free -= 1
            self._cond.notify_all()
        try:
            yield
        finally:
            with self._cond:
                self._free += 1
                self._cond.notify_all()

    def waiting(self) -> int:
        """Return the number of requests that wait for a slot."""
        with self._cond:
            return self._queued
