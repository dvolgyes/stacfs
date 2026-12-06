"""A thread-safe LRU cache with time limits and single-flight loading (§13)."""

import threading
import time
from collections import OrderedDict
from collections.abc import Callable

from stacfs.cache.bound import Bound


class Memo[K, V]:
    """An LRU cache whose concurrent misses for one key cause one load.

    A failed load stores nothing; its exception reaches every caller that
    started it.

    :ivar _data: Key to ``(value, deadline, weight)``, least recent first.
    :ivar _lock: Guards ``_data``, ``_total``, and ``_flights``.
    :ivar _flights: Key to ``(lock, users)`` of loads in progress.
    :ivar _bound: The limits.
    :ivar _weigh: Weight of a value.
    :ivar _clock: Monotonic seconds.
    :ivar _total: Sum of the stored weights.
    """

    _data: OrderedDict[K, tuple[V, float, int]]
    _lock: threading.Lock
    _flights: dict[K, tuple[threading.Lock, int]]
    _bound: Bound
    _weigh: Callable[[V], int]
    _clock: Callable[[], float]
    _total: int

    def __init__(
        self,
        bound: Bound,
        *,
        weigh: Callable[[V], int] = lambda _: 1,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create an empty cache.

        Args:
            bound: The limits.
            weigh: Weight of a value, for ``bound.weight``.
            clock: Monotonic seconds, for ``bound.ttl``.
        """
        self._data = OrderedDict()
        self._lock = threading.Lock()
        self._flights = {}
        self._bound = bound
        self._weigh = weigh
        self._clock = clock
        self._total = 0

    def get(self, key: K, load: Callable[[], V]) -> V:
        """Return the value of ``key``, loading it once on a miss.

        Args:
            key: The cache key.
            load: Produces the value; runs at most once per miss.

        Returns:
            The cached or loaded value.
        """
        found = self.find(key)
        if found is not None:
            return found[0]
        gate = self._enter(key)
        try:
            with gate:
                found = self.find(key)
                if found is not None:
                    return found[0]
                value = load()
                self.put(key, value)
                return value
        finally:
            self._leave(key)

    def find(self, key: K) -> tuple[V] | None:
        """Return ``(value,)`` when ``key`` holds a valid entry, else ``None``."""
        now = self._clock()
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            value, deadline, weight = entry
            if deadline < now:
                self._remove(key)
                return None
            self._data.move_to_end(key)
            if self._bound.sliding and self._bound.ttl is not None:
                self._data[key] = (value, now + self._bound.ttl, weight)
            return (value,)

    def holds(self, key: K) -> bool:
        """Return whether ``key`` holds a valid entry; its place in the LRU order stays."""
        with self._lock:
            entry = self._data.get(key)
            return entry is not None and entry[1] >= self._clock()

    def put(self, key: K, value: V) -> None:
        """Store a value, evicting the least recently used entries over the bound."""
        ttl = self._bound.ttl
        deadline = float("inf") if ttl is None else self._clock() + ttl
        weight = self._weigh(value)
        with self._lock:
            self._remove(key)
            self._data[key] = (value, deadline, weight)
            self._total += weight
            items, limit = self._bound.items, self._bound.weight
            while len(self._data) > 1 and (
                (items is not None and len(self._data) > items)
                or (limit is not None and self._total > limit)
            ):
                self._remove(next(iter(self._data)))

    def drop(self, key: K) -> None:
        """Remove ``key`` when present."""
        with self._lock:
            self._remove(key)

    def values(self) -> list[V]:
        """Return the stored values, valid or not, least recent first."""
        with self._lock:
            return [value for value, _, _ in self._data.values()]

    def _remove(self, key: K) -> None:
        entry = self._data.pop(key, None)
        if entry is not None:
            self._total -= entry[2]

    def _enter(self, key: K) -> threading.Lock:
        with self._lock:
            gate, users = self._flights.get(key, (threading.Lock(), 0))
            self._flights[key] = (gate, users + 1)
        return gate

    def _leave(self, key: K) -> None:
        with self._lock:
            gate, users = self._flights[key]
            if users == 1:
                del self._flights[key]
            else:
                self._flights[key] = (gate, users - 1)
