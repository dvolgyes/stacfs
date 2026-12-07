"""Background prefetch for sequential reads: the next block, then 8 MiB windows (§8.4)."""

import time
from collections.abc import Callable
from dataclasses import replace

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.data.blocks import BLOCK, Blocks, Key
from stacfs.data.filler import TAIL, Filler
from stacfs.data.ledger import Ledger
from stacfs.data.pool import Job
from stacfs.data.remote import Remote
from stacfs.data.streak import Streak
from stacfs.net.window import Window

GATE = 3
LONG = 8
WINDOW = 32
REFILL = 16


class Prefetch:
    """Fetches ahead in the background when a file handle reads in sequence.

    Two or more reads of one handle, each starting in the block where the
    one before ended or in the next block, at most ten seconds later, form
    a streak. A streak that covers :data:`GATE` consecutive blocks turns it
    on: a read that ends in the second half of its block fetches the next
    block. From :data:`LONG` covered blocks on, one request fetches a
    window of up to :data:`WINDOW` blocks whenever fewer than
    :data:`REFILL` prefetched blocks lie ahead. Blocks that are cached or being fetched are skipped,
    and prefetched blocks that no read has used yet take at most a quarter
    of the block cache.

    Reads of whole TIFF tiles count tiles instead of blocks, in a streak of
    their own: they never fetch the next block, and a window starts only
    after :data:`LONG` consecutive tiles. So a window of a COG, whose tiles
    lie close together, fetches no bytes beyond its tiles.

    :ivar _blocks: The block cache.
    :ivar _remote: Sends the requests.
    :ivar _run: Starts a job in the background; ``None`` turns prefetch off.
    :ivar _streaks: File handle to its streak.
    :ivar _tiled: File handle to its streak of tile reads, in tiles.
    :ivar _ledger: The prefetch budget and the open files.
    :ivar _clock: Monotonic seconds.
    """

    _blocks: Blocks
    _remote: Remote
    _run: Callable[[Job], None] | None
    _streaks: Memo[int, Streak]
    _tiled: Memo[int, Streak]
    _ledger: Ledger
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
        self._tiled = Memo(Bound(items=4096))
        self._ledger = Ledger(blocks.tally)
        self._clock = clock

    def opened(self, handle: int, url: str) -> None:
        """Record that the file handle ``handle`` reads ``url``."""
        self._ledger.opened(handle, url)

    def release(self, handle: int) -> None:
        """Forget a closed file handle; a window stops when no handle reads its URL."""
        self._streaks.drop(handle)
        self._tiled.drop(handle)
        self._ledger.closed(handle)

    def follow(
        self,
        url: str,
        handle: int | None,
        window: Window,
        total: int,
        *,
        tiles: range | None = None,
    ) -> None:
        """Count a read of ``window`` from the cache and start a prefetch when it is due.

        Args:
            url: The object URL.
            handle: The open file that reads; ``None`` starts no prefetch.
            window: The bytes read; ``window.stop`` is at most ``total``.
            total: The object size.
            tiles: The TIFF tiles, in file order, that hold the read.
        """
        tip = window.stop - 1
        blocks = range(window.start // BLOCK, tip // BLOCK + 1)
        self._ledger.seen(url, blocks)
        if self._run is None or handle is None:
            return
        streaks = self._streaks if tiles is None else self._tiled
        streak = self._step(streaks, handle, blocks if tiles is None else tiles)
        wanted = (
            _wanted(streak, tip, -(-total // BLOCK))
            if tiles is None or streak.count >= LONG
            else range(0)
        )
        holds = self._blocks.memo.holds
        keys = self._ledger.reserve(
            [(url, i) for i in wanted if not holds((url, i))],
            self._blocks.size // BLOCK // 4,
            holds,
        )
        if keys:
            streak = replace(streak, edge=keys[-1][1] + 1)
        streaks.put(handle, streak)
        if keys:
            self._run(lambda: self._fetch(url, keys, total))

    def _step(self, streaks: Memo[int, Streak], handle: int, span: range) -> Streak:
        found = streaks.find(handle)
        now = self._clock()
        last = span.stop - 1
        return (
            found[0].step(span.start, last, now)
            if found
            else Streak.start(span.start, last, now)
        )

    def _fetch(self, url: str, keys: list[Key], total: int) -> None:
        holds = self._blocks.memo.holds
        mine, _ = self._blocks.flights.claim([k for k in keys if not holds(k)])
        filler = None
        try:
            if mine:
                start = mine[0][1] * BLOCK
                stop = min((mine[-1][1] + 1) * BLOCK, total)
                if stop - start <= TAIL or self._ledger.open(url):
                    filler = Filler(
                        self._blocks, self._ledger, url, [i for _, i in mine], stop
                    )
                    _ = self._remote.download(
                        url,
                        filler,
                        stop - start,
                        window=Window(start, stop),
                        background=True,
                    )
        finally:
            self._blocks.flights.release(filler.unclaimed() if filler else mine)
            self._ledger.free(keys)


def _wanted(streak: Streak, tip: int, blocks: int) -> range:
    following = tip // BLOCK + 1
    if streak.reads < 2:
        return range(0)
    if streak.count >= LONG:
        start = max(following, streak.edge)
        if start - following >= REFILL:
            return range(0)
        return range(start, min(start + WINDOW, blocks))
    if streak.count >= GATE and tip % BLOCK >= BLOCK // 2:
        return range(following, min(following + 1, blocks))
    return range(0)
