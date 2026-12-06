"""The first size request of an item measures its other data files with it (§8.3)."""

import threading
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
    """Answers a size request only when ``together`` requests wait at once.

    A batch that is sent one by one breaks the barrier and fails.
    """

    asked: list[str]
    failing: frozenset[str]
    _gate: threading.Barrier

    def __init__(self, together: int, failing: Iterable[str] = ()) -> None:
        self.asked = []
        self.failing = frozenset(failing)
        self._gate = threading.Barrier(together, timeout=5)

    def size(self, url: str) -> Measure:
        self.asked.append(url)
        self._gate.wait()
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


def reader(tmp_path: Path, store: Store) -> Reader:
    spool = Spool(tmp_path, store, size=1 << 20, largest=1 << 20)
    return Reader(store, Blocks.sized(1 << 20), spool, ttl=60.0)


def unused() -> Iterable[str]:
    raise AssertionError


def test_a_miss_measures_the_siblings_together(tmp_path: Path) -> None:
    store = Store(3)
    with closing(reader(tmp_path, store)) as r:
        assert r.size(A, None, siblings=lambda: [B, C]) == len(A)
        assert r.size(B, None) == len(B)
        assert r.size(C, None) == len(C)
    assert sorted(store.asked) == [A, B, C]


def test_a_hit_measures_no_sibling(tmp_path: Path) -> None:
    store = Store(1)
    with closing(reader(tmp_path, store)) as r:
        assert r.size(A, 7, siblings=unused) == 7
        assert r.size(A, None) == len(A)
        assert r.size(A, None, siblings=unused) == len(A)
    assert store.asked == [A]


def test_a_sibling_failure_is_remembered(tmp_path: Path) -> None:
    store = Store(2, failing=[B])
    with closing(reader(tmp_path, store)) as r:
        assert r.size(A, None, siblings=lambda: [B]) == len(A)
        with pytest.raises(StacError) as caught:
            r.size(B, None)
        assert caught.value.code == EIO
    assert sorted(store.asked) == [A, B]


@pytest.mark.parametrize("path", [f"{BASE}/a.tif", f"{BASE}/assets/a/size"])
def test_a_data_file_measures_its_unknown_siblings(tmp_path: Path, path: str) -> None:
    store = Store(2)
    mount = using(make(tmp_path, remote=store), Many())
    assert "a.tif" in ls(mount, BASE)
    assert not store.asked
    _ = node(mount, path)
    other = node(mount, f"{BASE}/b.tif")
    assert isinstance(other, Payload)
    assert other.size == len(B)
    assert sorted(store.asked) == [A, B]
