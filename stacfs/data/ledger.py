"""The prefetch budget and the open files of each URL (§8.4)."""

import threading
from collections import Counter
from collections.abc import Callable

from stacfs.data.blocks import Key
from stacfs.tally import Tally


class Ledger:
    """Prefetched blocks that no read has used yet, and the open file handles.

    :ivar _lock: Guards the other members.
    :ivar _budget: Prefetched block not read yet to ``True``, or to
        ``False`` while its job waits or runs.
    :ivar _handles: Open file handle to its URL.
    :ivar _open: URL to its number of open file handles.
    :ivar _tally: Counts the prefetched blocks and those that a read used.
    """

    _lock: threading.Lock
    _budget: dict[Key, bool]
    _handles: dict[int, str]
    _open: Counter[str]
    _tally: Tally

    def __init__(self, tally: Tally) -> None:
        """Create an empty ledger.

        Args:
            tally: Counts the prefetched blocks and those that a read used.
        """
        self._lock = threading.Lock()
        self._budget = {}
        self._handles = {}
        self._open = Counter()
        self._tally = tally

    def opened(self, handle: int, url: str) -> None:
        """Record that ``handle`` reads ``url``."""
        with self._lock:
            self._handles[handle] = url
            self._open[url] += 1

    def closed(self, handle: int) -> None:
        """Record that ``handle`` was closed."""
        with self._lock:
            url = self._handles.pop(handle, None)
            if url is not None:
                self._open[url] -= 1
                if not self._open[url]:
                    del self._open[url]

    def open(self, url: str) -> bool:
        """Return whether a file handle reads ``url``."""
        with self._lock:
            return url in self._open

    def seen(self, url: str, blocks: range) -> None:
        """Take the read ``blocks`` of ``url`` out of the budget."""
        with self._lock:
            for i in blocks:
                if self._budget.get((url, i)):
                    del self._budget[url, i]
                    self._tally.blocks("prefetch_used")

    def reserve(
        self, keys: list[Key], most: int, held: Callable[[Key], bool]
    ) -> list[Key]:
        """Reserve budget for the first of ``keys`` that fit, and return them.

        Args:
            keys: The blocks to prefetch, in order.
            most: The most blocks in the budget.
            held: Whether the cache still holds a block; a prefetched block
                that it no longer holds leaves the budget.

        Returns:
            The reserved blocks, none of them reserved before.
        """
        with self._lock:
            for key in [k for k, done in self._budget.items() if done]:
                if not held(key):
                    del self._budget[key]
            free = [k for k in keys if k not in self._budget]
            room = max(0, most - len(self._budget))
            for key in free[:room]:
                self._budget[key] = False
            return free[:room]

    def stored(self, key: Key) -> None:
        """Record that a prefetched block was stored; call before the cache sees it."""
        with self._lock:
            self._budget[key] = True
        self._tally.blocks("prefetched")

    def free(self, keys: list[Key]) -> None:
        """End the reservations of ``keys`` that were not stored."""
        with self._lock:
            for key in keys:
                if self._budget.get(key) is False:
                    del self._budget[key]
