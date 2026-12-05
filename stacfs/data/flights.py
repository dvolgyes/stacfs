"""Claims on keys that are being loaded, for single-flight loads of many keys (§13)."""

import threading
from collections.abc import Hashable, Iterable


class Flights[K: Hashable]:
    """The keys that one caller loads; others wait for them.

    :ivar _lock: Guards ``_events``.
    :ivar _events: Claimed key to the event set when its load ends.
    """

    _lock: threading.Lock
    _events: dict[K, threading.Event]

    def __init__(self) -> None:
        """Create with no claims."""
        self._lock = threading.Lock()
        self._events = {}

    def claim(self, keys: Iterable[K]) -> tuple[list[K], list[threading.Event]]:
        """Claim the free keys.

        Args:
            keys: The keys to load.

        Returns:
            The keys claimed by this caller, and the events of the keys that
            others load.
        """
        mine: list[K] = []
        theirs: list[threading.Event] = []
        with self._lock:
            for key in keys:
                event = self._events.get(key)
                if event is None:
                    self._events[key] = threading.Event()
                    mine.append(key)
                else:
                    theirs.append(event)
        return mine, theirs

    def release(self, keys: Iterable[K]) -> None:
        """End the claims on ``keys`` and wake their waiters, after success or failure."""
        with self._lock:
            for key in keys:
                self._events.pop(key).set()
