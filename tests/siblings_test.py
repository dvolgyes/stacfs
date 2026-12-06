"""The second size request of an item within 5 s measures its other data files (§8.3)."""

import threading
import time
from collections.abc import Iterable
from contextlib import closing
from errno import EIO
from pathlib import Path

import pytest

from stacfs.backends.doc import Doc
from stacfs.data.blocks import Blocks
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.errors import StacError
from stacfs.net.measure import Measure
from stacfs.nodes.payload import Payload
from tests.fakes import Backend, Remote, ls, make, node, using

A, B, C = (f"https://data.example/{n}.tif" for n in "abc")
BASE = "/cdse/a%2Fb/many"


class Store(Remote):
    """Answers a size request of ``paired`` only when ``together`` of them wait at once.

    A batch that is sent one by one breaks the barrier and fails.
    """

    asked: list[str]
    failing: frozenset[str]
    paired: frozenset[str]
    _gate: threading.Barrier

    def __init__(
        self, together: int, failing: Iterable[str] = (), paired: Iterable[str] = ()
    ) -> None:
        self.asked = []
        self.failing = frozenset(failing)
        self.paired = frozenset(paired)
        self._gate = threading.Barrier(together, timeout=5)

    def size(self, url: str) -> Measure:
        self.asked.append(url)
        if url in self.paired:
            _ = self._gate.wait()
        if url in self.failing:
            raise StacError(EIO, f"HEAD {url}: failed")
        return Measure(len(url))


class Many(Backend):
    """Serves item ``many``: two data files of unknown size, one declared, one without href."""

    def item(self, cid: str, iid: str) -> Doc | None:
        if iid != "many":
            return super().item(cid, iid)
        assets = {
            "a": {"href": A, "type": "image/tiff"},
            "b": {"href": B, "type": "image/tiff"},
            "c": {"href": C, "type": "image/tiff", "file:size": 5},
            "d": {"type": "image/tiff"},
        }
        return {"type": "Feature", "id": "many", "properties": {}, "assets": assets}


def reader(tmp_path: Path, store: Store, now: list[float] | None = None) -> Reader:
    spool = Spool(tmp_path, size=1 << 20, largest=1 << 20)
    clock = (lambda: now[0]) if now else time.monotonic
    return Reader(store, Blocks.sized(1 << 20), spool, ttl=60.0, clock=clock)


def unused() -> Iterable[str]:
    raise AssertionError


def test_a_second_sibling_within_5_s_measures_the_rest_together(
    tmp_path: Path,
) -> None:
    now = [0.0]
    store = Store(2, paired=[B, C])
    with closing(reader(tmp_path, store, now)) as r:
        assert r.size(A, None, siblings=lambda: [B, C]) == len(A)
        now[0] = 4.0
        assert r.size(B, None, siblings=lambda: [C]) == len(B)
        assert r.size(C, None) == len(C)
    assert sorted(store.asked) == [A, B, C]


def test_one_size_request_or_a_late_sibling_measures_no_other(tmp_path: Path) -> None:
    now = [0.0]
    store = Store(1)
    with closing(reader(tmp_path, store, now)) as r:
        assert r.size(A, None, siblings=lambda: [B, C]) == len(A)
        now[0] = 6.0
        assert r.size(B, None, siblings=lambda: [C]) == len(B)
    assert store.asked == [A, B]


def test_a_hit_measures_no_sibling(tmp_path: Path) -> None:
    store = Store(1)
    with closing(reader(tmp_path, store)) as r:
        assert r.size(A, 7, siblings=unused) == 7
        assert r.size(A, None) == len(A)
        assert r.size(A, None, siblings=unused) == len(A)
    assert store.asked == [A]


def test_a_sibling_failure_is_remembered(tmp_path: Path) -> None:
    store = Store(2, failing=[B], paired=[B, C])
    with closing(reader(tmp_path, store)) as r:
        assert r.size(A, None, siblings=lambda: [B, C]) == len(A)
        assert r.size(C, None, siblings=lambda: [B]) == len(C)
        with pytest.raises(StacError) as caught:
            r.size(B, None)
        assert caught.value.code == EIO
    assert sorted(store.asked) == [A, B, C]


@pytest.mark.parametrize("path", [f"{BASE}/a.tif", f"{BASE}/assets/a/size"])
def test_one_data_file_sends_one_size_request(tmp_path: Path, path: str) -> None:
    store = Store(1)
    mount = using(make(tmp_path, remote=store), Many())
    assert "a.tif" in ls(mount, BASE)
    assert not store.asked
    _ = node(mount, path)
    assert store.asked == [A]
    other = node(mount, f"{BASE}/b.tif")
    assert isinstance(other, Payload)
    assert other.size == len(B)
    assert sorted(store.asked) == [A, B]
