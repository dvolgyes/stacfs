"""Sequential reads fetch ahead; other reads fetch only their blocks (§8.4)."""

import tempfile
from pathlib import Path

from hypothesis import given, settings
from hypothesis import strategies as hs

from stacfs.data.blocks import BLOCK, Blocks
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.net.measure import Measure
from stacfs.net.sink import Sink
from stacfs.net.window import Window

URL = "https://data.example/b.tif"
READ = 4 * BLOCK
DATA = bytes(range(251)) * ((24 << 20) // 251 + 7)


class Store:
    """Answers every range and records it."""

    windows: list[Window]

    def __init__(self) -> None:
        self.windows = []

    def read(self, url: str, window: Window) -> bytes | None:
        self.windows.append(window)
        return DATA[window.start : window.stop]

    def size(self, url: str) -> Measure:
        return Measure(len(DATA))

    def download(
        self,
        url: str,
        sink: Sink,
        limit: int,
        *,
        window: Window | None = None,
        background: bool = False,
    ) -> int:
        raise AssertionError(url)

    def fetched(self) -> int:
        return sum(w.stop - w.start for w in self.windows)


def reader(tmp: Path, store: Store) -> Reader:
    spool = Spool(tmp, store, size=1 << 20, largest=1 << 20)
    return Reader(store, Blocks.sized(256 << 20), spool, ttl=60.0)


def read(r: Reader, offset: int, length: int = READ) -> bytes:
    return r.read(URL, offset, length, len(DATA))


def test_a_sequential_copy_needs_few_requests(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    copied = b"".join(read(r, offset) for offset in range(0, len(DATA), READ))
    assert copied == DATA
    assert len(store.windows) <= 8
    assert store.fetched() == len(DATA)


def test_scattered_reads_fetch_only_their_blocks(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    offsets = range((len(DATA) // READ - 1) * READ, 0, -3 * READ)
    for offset in offsets:
        assert read(r, offset) == DATA[offset : offset + READ]
    assert store.fetched() == len(offsets) * READ


def test_a_read_across_two_tiles_fetches_nothing_extra(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    for offset in (8 * READ, 9 * READ):
        assert read(r, offset) == DATA[offset : offset + READ]
    assert store.fetched() == 2 * READ


def test_a_seek_back_starts_over(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    for offset in range(0, 8 * READ, READ):
        read(r, offset)
    store.windows.clear()
    for offset in (20 * READ, 21 * READ):
        read(r, offset)
    assert store.fetched() == 2 * READ


@settings(max_examples=60, deadline=None)
@given(
    hs.lists(
        hs.tuples(hs.integers(0, len(DATA) - 1), hs.integers(1, 3 * READ)),
        min_size=1,
        max_size=12,
    )
)
def test_any_reads_are_byte_exact(reads: list[tuple[int, int]]) -> None:
    store = Store()
    with tempfile.TemporaryDirectory() as tmp:
        r = reader(Path(tmp), store)
        for offset, length in reads:
            assert read(r, offset, length) == DATA[offset : offset + length]
    assert all(w.stop <= len(DATA) for w in store.windows)


def test_a_cog_window_read_fetches_only_its_blocks(tmp_path: Path) -> None:
    store = Store()
    r = reader(tmp_path, store)
    for offset, length in ((0, 16384), (20959232, 4096), (20963328, 16384)):
        assert read(r, offset, length) == DATA[offset : offset + length]
    assert store.fetched() == 3 * BLOCK
