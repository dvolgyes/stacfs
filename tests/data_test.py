"""Asset data: block cache, spool, size order, strategy (§8.2–§8.4)."""

import threading
import time
from errno import EACCES, EIO, ENOENT
from pathlib import Path

import pytest

from stacfs.data.blocks import BLOCK, Blocks
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.errors import StacError
from stacfs.net.measure import Measure
from stacfs.net.sink import Sink
from stacfs.net.window import Window

URL = "https://data.example/a.tif"
DATA = bytes(range(256)) * (BLOCK * 5 // 256 + 3)


class Fake:
    """An object store that answers ranges or ignores them."""

    data: bytes
    ranges: bool
    head: bool
    reads: list[Window]
    downloads: int
    delay: float
    sizes: int
    fail: int | None

    def __init__(
        self, data: bytes = DATA, *, ranges: bool = True, head: bool = True
    ) -> None:
        self.data = data
        self.ranges = ranges
        self.head = head
        self.reads = []
        self.downloads = 0
        self.delay = 0.0
        self.sizes = 0
        self.fail = None

    def read(self, url: str, window: Window) -> bytes | None:
        assert url == URL
        self.reads.append(window)
        time.sleep(self.delay)
        return self.data[window.start : window.stop] if self.ranges else None

    def size(self, url: str) -> Measure:
        self.sizes += 1
        if self.fail is not None:
            raise StacError(self.fail, f"HEAD {url}: failed")
        return Measure(len(self.data) if self.head else None, ranged=self.ranges)

    def download(
        self,
        url: str,
        sink: Sink,
        limit: int,
        *,
        window: Window | None = None,
        background: bool = False,
    ) -> int:
        self.downloads += 1
        if len(self.data) > limit:
            raise StacError(EIO, "too large")
        sink(self.data)
        return len(self.data)


def reader(
    tmp_path: Path, fake: Fake, *, blocks: int = 1 << 30, spool: int = 1 << 30
) -> Reader:
    return Reader(
        fake,
        Blocks.sized(blocks),
        Spool(tmp_path, size=spool, largest=len(DATA)),
        ttl=60.0,
    )


@pytest.mark.parametrize(
    ("offset", "length"),
    [(0, 1), (0, BLOCK), (BLOCK - 3, 7), (100, 3 * BLOCK), (len(DATA) - 5, 100)],
)
def test_reads_are_byte_exact(tmp_path: Path, offset: int, length: int) -> None:
    for fake in (Fake(), Fake(ranges=False)):
        (tmp_path / str(fake.ranges)).mkdir()
        r = reader(tmp_path / str(fake.ranges), fake)
        got = r.read(URL, offset, length, len(DATA))
        assert got == DATA[offset : offset + length]


def test_past_the_end_is_empty(tmp_path: Path) -> None:
    fake = Fake()
    r = reader(tmp_path, fake)
    assert r.read(URL, len(DATA), 10, len(DATA)) == b""
    assert not fake.reads


def test_missing_runs_are_coalesced_and_cached(tmp_path: Path) -> None:
    fake = Fake()
    r = reader(tmp_path, fake)
    r.read(URL, BLOCK + 1, 1, len(DATA))
    r.read(URL, 0, 4 * BLOCK, len(DATA))
    assert fake.reads == [
        Window(BLOCK, 2 * BLOCK),
        Window(0, BLOCK),
        Window(2 * BLOCK, 4 * BLOCK),
    ]
    r.read(URL, 10, 3 * BLOCK, len(DATA))
    assert len(fake.reads) == 3
    assert r.access(URL, len(DATA)) == "range"


def test_last_block_is_cut_at_the_size(tmp_path: Path) -> None:
    fake = Fake()
    r = reader(tmp_path, fake)
    r.read(URL, len(DATA) - 1, 10, len(DATA))
    assert fake.reads == [Window(len(DATA) // BLOCK * BLOCK, len(DATA))]


def test_a_short_object_is_an_error(tmp_path: Path) -> None:
    r = reader(tmp_path, Fake())
    with pytest.raises(StacError) as err:
        r.read(URL, len(DATA), 10, len(DATA) + 10)
    assert err.value.code == EIO


def test_concurrent_reads_fetch_each_block_once(tmp_path: Path) -> None:
    fake = Fake()
    fake.delay = 0.05
    r = reader(tmp_path, fake)
    out: list[bytes] = []
    threads = [
        threading.Thread(
            target=lambda: out.append(r.read(URL, 0, 2 * BLOCK, len(DATA)))
        )
        for _ in range(8)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert out == [DATA[: 2 * BLOCK]] * 8
    assert fake.reads == [Window(0, 2 * BLOCK)]


def test_ignored_ranges_spool_once(tmp_path: Path) -> None:
    fake = Fake(ranges=False)
    r = reader(tmp_path, fake)
    assert r.read(URL, 5, 10, len(DATA)) == DATA[5:15]
    assert r.read(URL, BLOCK * 3, 10, len(DATA)) == DATA[BLOCK * 3 : BLOCK * 3 + 10]
    assert r.access(URL, len(DATA)) == "spool"
    assert (fake.downloads, len(fake.reads)) == (1, 1)
    assert [p.suffix for p in tmp_path.iterdir()] == [""]


def test_spool_evicts_and_reloads(tmp_path: Path) -> None:
    fake = Fake(ranges=False)
    spool = Spool(tmp_path, size=len(DATA), largest=len(DATA))
    other = "https://data.example/b.tif"
    assert spool.read(URL, Window(0, 3), fake.download) == DATA[:3]
    assert spool.read(other, Window(0, 3), fake.download) == DATA[:3]
    assert len(list(tmp_path.iterdir())) == 1
    assert spool.read(URL, Window(1, 4), fake.download) == DATA[1:4]
    assert fake.downloads == 3


def test_a_removed_spool_file_is_downloaded_again(tmp_path: Path) -> None:
    fake = Fake(ranges=False)
    spool = Spool(tmp_path, size=1 << 30, largest=len(DATA))
    assert spool.size(URL, fake.download) == len(DATA)
    for path in tmp_path.iterdir():
        path.unlink()
    assert spool.read(URL, Window(1, 4), fake.download) == DATA[1:4]
    for path in tmp_path.iterdir():
        path.unlink()
    assert spool.size(URL, fake.download) == len(DATA)
    assert fake.downloads == 3


def test_spool_limit_and_cleanup(tmp_path: Path) -> None:
    fake = Fake(ranges=False)
    spool = Spool(tmp_path, size=1 << 30, largest=10)
    with pytest.raises(StacError):
        spool.read(URL, Window(0, 3), fake.download)
    assert not list(tmp_path.iterdir())


def test_size_order(tmp_path: Path) -> None:
    fake = Fake()
    r = reader(tmp_path, fake)
    assert r.size(URL, 7) == 7
    for bad in (0, -1, True, "7", 7.0, None):
        assert r.size(URL, bad) == len(DATA)
    fake.head = False
    fresh = reader(tmp_path, fake)
    assert fresh.size(URL, None) == len(DATA)
    assert fake.downloads == 1


def test_a_size_without_ranges_selects_the_spool(tmp_path: Path) -> None:
    fake = Fake(ranges=False)
    r = reader(tmp_path, fake)
    assert r.size(URL, None) == len(DATA)
    assert r.strategy(URL) == "spool"
    assert r.read(URL, 5, 10, len(DATA)) == DATA[5:15]
    assert (fake.reads, fake.downloads) == ([], 1)


def test_absence_is_remembered(tmp_path: Path) -> None:
    fake = Fake()
    fake.fail = ENOENT
    r = reader(tmp_path, fake)
    for _ in range(3):
        with pytest.raises(StacError) as caught:
            r.size(URL, None)
        assert caught.value.code == ENOENT
    assert fake.sizes == 1
    assert r.known(URL, None) is None


@pytest.mark.parametrize("code", [EIO, EACCES])
def test_other_failures_are_remembered_briefly(tmp_path: Path, code: int) -> None:
    fake = Fake()
    fake.fail = code
    now = [0.0]
    r = Reader(
        fake,
        Blocks.sized(1 << 20),
        Spool(tmp_path, size=1 << 20, largest=len(DATA)),
        ttl=3600.0,
        failed=60.0,
        clock=lambda: now[0],
    )
    for _ in range(3):
        with pytest.raises(StacError) as caught:
            r.size(URL, None)
        assert caught.value.code == code
    assert fake.sizes == 1
    assert r.known(URL, None) is None
    fake.fail = None
    now[0] = 61.0
    assert r.size(URL, None) == len(DATA)
    assert fake.sizes == 2
