"""Background prefetch of the next block for sequential reads (§8.4)."""

from collections.abc import Callable
from pathlib import Path

from stacfs.data.blocks import BLOCK, Blocks
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.net.measure import Measure
from stacfs.net.sink import Sink
from stacfs.net.window import Window

URL = "https://data.example/c.tif"
DATA = (bytes(range(251)) * (40 * BLOCK // 251 + 1))[: 40 * BLOCK]
TAIL = BLOCK - 4096

type Job = Callable[[], None]


class Store:
    """Answers ranges; records foreground reads and background windows."""

    reads: list[Window]
    ahead: list[Window]
    ranges: bool

    def __init__(self, *, ranges: bool = True) -> None:
        self.reads = []
        self.ahead = []
        self.ranges = ranges

    def read(self, url: str, window: Window) -> bytes | None:
        self.reads.append(window)
        return DATA[window.start : window.stop] if self.ranges else None

    def size(self, url: str) -> Measure:
        return Measure(len(DATA), ranged=self.ranges)

    def download(
        self,
        url: str,
        sink: Sink,
        limit: int,
        *,
        window: Window | None = None,
        background: bool = False,
    ) -> int:
        if window is None:
            window = Window(0, len(DATA))
        else:
            assert background
            self.ahead.append(window)
        data = DATA[window.start : window.stop]
        return sum(sink(data[i : i + 16384]) for i in range(0, len(data), 16384))


class Clock:
    now: float

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class Held:
    """Keeps started jobs until the test runs them."""

    jobs: list[Job]

    def __init__(self) -> None:
        self.jobs = []

    def __call__(self, job: Job) -> None:
        self.jobs.append(job)

    def flush(self) -> None:
        while self.jobs:
            self.jobs.pop(0)()


def reader(
    tmp: Path,
    store: Store,
    *,
    clock: Clock | None = None,
    run: Callable[[Job], None] = lambda job: job(),
    cache: int = 1 << 30,
) -> Reader:
    spool = Spool(tmp, store, size=len(DATA), largest=len(DATA))
    return Reader(
        store,
        Blocks.sized(cache),
        spool,
        ttl=60.0,
        clock=clock or Clock(),
        run=run,
    )


def tail(r: Reader, block: int, handle: int = 1) -> bytes:
    """Read the last 4 KiB of ``block``, a read in its second half."""
    offset = block * BLOCK + TAIL
    return r.read(URL, offset, 4096, len(DATA), handle=handle)


def test_three_consecutive_blocks_fetch_the_next_one_ahead(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    for block in (10, 11, 12):
        assert tail(r, block) == DATA[block * BLOCK + TAIL : (block + 1) * BLOCK]
    assert store.ahead == [Window(13 * BLOCK, 14 * BLOCK)]
    store.reads.clear()
    assert tail(r, 13) == DATA[13 * BLOCK + TAIL : 14 * BLOCK]
    assert not store.reads


def test_two_blocks_fetch_nothing_ahead(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    tail(r, 23)
    tail(r, 24)
    assert not store.ahead


def test_a_read_across_a_border_counts_once(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    start = 5 * BLOCK + TAIL
    r.read(URL, start, 2 * BLOCK, len(DATA), handle=1)
    tail(r, 7)
    assert not store.ahead


def test_a_read_in_the_first_half_waits(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    tail(r, 0)
    tail(r, 1)
    r.read(URL, 2 * BLOCK, 4096, len(DATA), handle=1)
    assert not store.ahead
    tail(r, 2)
    assert store.ahead == [Window(3 * BLOCK, 4 * BLOCK)]


def test_repeated_reads_of_one_block_neither_count_nor_reset(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    tail(r, 3)
    tail(r, 4)
    tail(r, 4)
    r.read(URL, 4 * BLOCK, 4096, len(DATA), handle=1)
    assert not store.ahead
    tail(r, 5)
    assert store.ahead == [Window(6 * BLOCK, 7 * BLOCK)]


def test_a_jump_resets_the_count(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    for block in (3, 4, 9, 10):
        tail(r, block)
    assert not store.ahead


def test_a_step_after_ten_seconds_resets_the_count(tmp_path: Path) -> None:
    store = Store()
    clock = Clock()
    r = reader(tmp_path, store, clock=clock)
    tail(r, 23)
    clock.now = 10.0
    tail(r, 24)
    clock.now = 30.0
    tail(r, 25)
    assert not store.ahead
    clock.now = 39.0
    tail(r, 26)
    clock.now = 48.0
    tail(r, 27)
    assert store.ahead == [Window(28 * BLOCK, 29 * BLOCK)]


def test_handles_are_tracked_apart(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    for block in (0, 1, 2):
        tail(r, block, handle=1)
        tail(r, 30 - block, handle=2)
    assert store.ahead == [Window(3 * BLOCK, 4 * BLOCK)]


def test_a_released_handle_starts_over(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    tail(r, 0)
    tail(r, 1)
    r.release(1)
    tail(r, 2)
    assert not store.ahead


def test_reads_without_a_handle_fetch_nothing_ahead(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    for block in (0, 1, 2):
        r.read(URL, block * BLOCK + TAIL, 4096, len(DATA))
    assert not store.ahead


def test_the_last_block_has_nothing_ahead(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    last = len(DATA) // BLOCK - 1
    for block in (last - 2, last - 1, last):
        tail(r, block)
    assert not store.ahead


def test_spooled_objects_fetch_nothing_ahead(tmp_path: Path) -> None:
    store = Store(ranges=False)
    r = reader(tmp_path, store)
    for block in (0, 1, 2):
        tail(r, block)
    assert not store.ahead


def test_a_queued_job_skips_a_block_that_a_read_fetched(tmp_path: Path) -> None:
    store = Store()
    held = Held()
    r = reader(tmp_path, store, run=held)
    for block in (0, 1, 2, 3):
        tail(r, block)
    held.flush()
    assert store.ahead == [Window(4 * BLOCK, 5 * BLOCK)]


def test_unread_prefetched_blocks_stay_within_a_quarter_of_the_cache(
    tmp_path: Path,
) -> None:
    store = Store()
    held = Held()
    r = reader(tmp_path, store, run=held, cache=16 * BLOCK)
    for handle in range(1, 7):
        for block in (0, 1, 2):
            tail(r, 5 * handle + block, handle=handle)
    held.flush()
    assert len(store.ahead) == 4
    for handle, first in ((7, 0), (8, 34)):
        for block in (0, 1, 2):
            tail(r, first + block, handle=handle)
    held.flush()
    assert len(store.ahead) == 4
    store.reads.clear()
    tail(r, 8, handle=99)
    assert not store.reads
    tail(r, 30, handle=10)
    tail(r, 31, handle=10)
    tail(r, 32, handle=10)
    held.flush()
    assert store.ahead[4:] == [Window(33 * BLOCK, 34 * BLOCK)]
