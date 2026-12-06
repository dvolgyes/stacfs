"""Background prefetch of the next block for sequential reads (§8.4)."""

import threading
import time
from collections.abc import Callable

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.data.blocks import BLOCK, Blocks, Key
from stacfs.data.pool import Job
from stacfs.data.remote import Remote
from stacfs.data.streak import Streak
from stacfs.net.window import Window

GATE = 3


class Prefetch:
    """Fetches the next block in the background when a file handle reads in sequence.

    Reads of one handle that start in :data:`GATE` consecutive blocks, each
    at most ten seconds after the one before, turn it on. Then a read that
    ends in the second half of its block fetches the next block, when that
    block is neither cached nor being fetched. Prefetched blocks that no
    read has used yet take at most a quarter of the block cache.

    :ivar _blocks: The block cache.
    :ivar _remote: Sends the requests.
    :ivar _run: Starts a job in the background; ``None`` turns prefetch off.
    :ivar _streaks: File handle to its streak.
    :ivar _lock: Guards ``_budget``.
    :ivar _budget: Prefetched block not read yet to ``True``, or to
        ``False`` while its job waits or runs.
    :ivar _clock: Monotonic seconds.
    """

    _blocks: Blocks
    _remote: Remote
    _run: Callable[[Job], None] | None
    _streaks: Memo[int, Streak]
    _lock: threading.Lock
    _budget: dict[Key, bool]
    _clock: Callable[[], float]

    def __init__(
        self,
        blocks: Blocks,
        remote: Remote,
        run: Callable[[Job], None] | None,
        *,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create a prefetcher.

        Args:
            blocks: The block cache.
            remote: Sends the requests.
            run: Starts a job in the background; ``None`` turns prefetch off.
            clock: Monotonic seconds.
        """
        self._blocks = blocks
        self._remote = remote
        self._run = run
        self._streaks = Memo(Bound(items=4096))
        self._lock = threading.Lock()
        self._budget = {}
        self._clock = clock

    def follow(self, url: str, handle: int | None, window: Window, total: int) -> None:
        """Count a read of ``window`` from the cache and start a prefetch when it is due.

        Args:
            url: The object URL.
            handle: The open file that reads; ``None`` starts no prefetch.
            window: The bytes read; ``window.stop`` is at most ``total``.
            total: The object size.
        """
        first, tip = window.start // BLOCK, window.stop - 1
        with self._lock:
            for i in range(first, tip // BLOCK + 1):
                if self._budget.get((url, i)):
                    del self._budget[url, i]
        if self._run is None or handle is None:
            return
        last = self._streaks.find(handle)
        now = self._clock()
        streak = last[0].step(first, now) if last else Streak(first, 1, now)
        self._streaks.put(handle, streak)
        following = tip // BLOCK + 1
        key = (url, following)
        if (
            streak.count < GATE
            or tip % BLOCK < BLOCK // 2
            or following * BLOCK >= total
            or self._blocks.memo.holds(key)
        ):
            return
        with self._lock:
            if key in self._budget or self._used() >= self._blocks.size // BLOCK // 4:
                return
            self._budget[key] = False
        self._run(lambda: self._fetch(key, total))

    def release(self, handle: int) -> None:
        """Forget the streak of a closed file handle."""
        self._streaks.drop(handle)

    def _used(self) -> int:
        for key in [k for k, done in self._budget.items() if done]:
            if not self._blocks.memo.holds(key):
                del self._budget[key]
        return len(self._budget)

    def _fetch(self, key: Key, total: int) -> None:
        url, index = key
        mine, _ = (
            ([], [])
            if self._blocks.memo.holds(key)
            else self._blocks.flights.claim([key])
        )
        try:
            if mine:
                start = index * BLOCK
                stop = min(start + BLOCK, total)
                data = bytearray()
                _ = self._remote.download(
                    url,
                    lambda chunk: data.extend(chunk) or len(chunk),
                    stop - start,
                    window=Window(start, stop),
                    background=True,
                )
                if len(data) == stop - start:
                    with self._lock:
                        self._budget[key] = True
                    self._blocks.memo.put(key, bytes(data))
        finally:
            self._blocks.flights.release(mine)
            with self._lock:
                if self._budget.get(key) is False:
                    del self._budget[key]
