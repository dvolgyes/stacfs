"""Listings send exactly the attributes of ``getattr``, and no request for them (§11)."""

import os
import stat as st
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

import pytest

from stacfs._vendor.mfusepy import FuseOSError
from stacfs.backends.cached import Cached
from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.page import Page
from stacfs.config.lifetimes import Lifetimes
from stacfs.fs.stacfs import Stacfs
from stacfs.invalid import Invalid
from stacfs.net.measure import Measure
from stacfs.net.window import Window
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.products.tree import tree as products
from stacfs.query.model import Query
from stacfs.search.queries import Queries
from tests.fakes import Backend, Remote, make, node, with_tree
from tests.product_test import LISTINGS, Fetch

COLL = "/cdse/a%2Fb"
ITEM = f"{COLL}/S2A_1"
WRITTEN = {
    "/?q=mine": b'{"limit": 2}',
    f"{COLL}/?q=mine": b'{"limit": 2}',
    "/?q=bad": b"{",
    "/?q=empty": None,
}
UNLISTED = ("/?q=limit=1", f"{COLL}/?q=limit=1", "/cdse/?q=limit=1")


class Counting(Backend):
    """Counts every call, searches included."""

    calls: int

    def __init__(self) -> None:
        super().__init__()
        self.calls = 0

    def root(self) -> Doc:
        self.calls += 1
        return super().root()

    def collections(self) -> tuple[Doc, ...]:
        self.calls += 1
        return super().collections()

    def collection(self, cid: str) -> Doc | None:
        self.calls += 1
        return super().collection(cid)

    def item(self, cid: str, iid: str) -> Doc | None:
        self.calls += 1
        return super().item(cid, iid)

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        self.calls += 1
        return super().search(query, cursor)


class Counted(Remote):
    """Counts reads and size requests."""

    calls: int = 0

    def read(self, url: str, window: Window) -> bytes | None:
        self.calls += 1
        return super().read(url, window)

    def size(self, url: str) -> Measure:
        self.calls += 1
        return super().size(url)


@dataclass(frozen=True)
class Tree:
    """A mount behind the object cache, with its request counters."""

    ops: Stacfs
    mount: Mount
    backends: tuple[Counting, ...]
    remote: Counted
    fetch: Fetch

    def requests(self) -> int:
        """Return every request sent so far."""
        listings = len(self.fetch.asked)
        return self.remote.calls + listings + sum(b.calls for b in self.backends)


@pytest.fixture
def tree(tmp_path: Path) -> Tree:
    return grow(tmp_path)


def grow(tmp_path: Path) -> Tree:
    """Build the counted mount with two written query directories."""
    remote = Counted()
    fetch = Fetch(LISTINGS)
    base = with_tree(make(tmp_path, remote=remote), products(fetch, ttl=60.0))
    backends = {n: Counting() for n in base.sources}
    mount = replace(
        base,
        queries=Queries(most=len(WRITTEN)),
        sources={
            n: replace(s, backend=Cached(backends[n], Lifetimes()))
            for n, s in base.sources.items()
        },
    )
    ops = Stacfs(
        mount, owner=(1, 2), mtime=7, close=lambda: None, invalidate=lambda _: None
    )
    for path, data in WRITTEN.items():
        ops.mkdir(path, 0o755)
        if data is not None:
            fh = ops.create(f"{path}/filter.json", 0o644, os.O_WRONLY)
            ops.write(None, data, 0, fh)
            ops.release(None, fh)
    return Tree(ops, mount, tuple(backends.values()), remote, fetch)


def entries(ops: Stacfs, path: str) -> dict[str, dict[str, int]]:
    """Return the attributes of each entry of ``path``, without ``.`` and ``..``."""
    return {name: attrs for name, attrs, _ in ops.readdir(path, 0)[2:]}


def child(path: str, name: str) -> str:
    return f"{path.rstrip('/')}/{name}"


def dirs(ops: Stacfs) -> Iterator[str]:
    """Yield every directory below the root and the unlisted query directories."""
    todo = ["/", *UNLISTED]
    while todo:
        path = todo.pop()
        yield path
        for name, attrs in entries(ops, path).items():
            if st.S_ISDIR(attrs.get("st_mode") or mode(ops, child(path, name))):
                todo.append(child(path, name))


def mode(ops: Stacfs, path: str) -> int:
    """Return the mode of ``path``; ``0`` for a listed name that fails to resolve.

    Assets without ``href`` list files that do not exist, and the fake remote
    refuses ``s3://`` reads.
    """
    try:
        return ops.getattr(path, None)["st_mode"]
    except FuseOSError:
        return 0


def unknown(ops: Stacfs, path: str) -> set[str]:
    """Return the entries of ``path`` that the kernel must look up."""
    return {n for n, attrs in entries(ops, path).items() if "st_nlink" not in attrs}


def test_attributes_equal_getattr(tree: Tree) -> None:
    sent = 0
    for path in dirs(tree.ops):
        for name, attrs in entries(tree.ops, path).items():
            if "st_nlink" in attrs:
                sent += 1
                assert attrs == tree.ops.getattr(child(path, name), None), (path, name)
    assert sent > 300


def test_other_entries_carry_the_type_of_getattr(tree: Tree) -> None:
    typed = 0
    for path in dirs(tree.ops):
        listed = entries(tree.ops, path)
        for name, attrs in listed.items():
            if "st_nlink" in attrs:
                continue
            found = mode(tree.ops, child(path, name))
            assert set(attrs) == {"st_ino", "st_mode"}, (path, name)
            if found:
                typed += 1
                assert attrs["st_mode"] == st.S_IFMT(found), (path, name)
    assert typed > 10


def test_known_entries_send_no_request(tree: Tree) -> None:
    for path in list(dirs(tree.ops)):
        folder = node(tree.mount, path)
        assert isinstance(folder, Folder)
        names = set(folder.names())
        before = tree.requests()
        known = folder.known()
        assert tree.requests() == before, path
        assert set(known) <= names, path


def test_modes_name_a_file_type(tree: Tree) -> None:
    kinds = {st.S_IFDIR, st.S_IFREG, st.S_IFLNK}
    for path in dirs(tree.ops):
        modes = [
            a["st_mode"] for a in entries(tree.ops, path).values() if "st_mode" in a
        ]
        assert {st.S_IFMT(m) for m in modes} <= kinds, path


@pytest.mark.parametrize(
    "path",
    ["/", "/cdse", "/nbs", "/nbs/Nice", f"{COLL}/summaries", f"{COLL}/assets"],
)
def test_catalog_entries_are_known(tree: Tree, path: str) -> None:
    registered = {
        PurePosixPath(p).name for p in WRITTEN if str(PurePosixPath(p).parent) == path
    }
    assert unknown(tree.ops, path) == registered


def test_sizes_become_known_after_a_head(tree: Tree) -> None:
    assert unknown(tree.ops, ITEM) == {"B08.jp2", "nohref.png"}
    tree.ops.getattr(f"{ITEM}/B08.jp2", None)
    assert unknown(tree.ops, ITEM) == {"nohref.png"}
    assert unknown(tree.ops, f"{ITEM}/assets/B08") == {"access"}


def test_access_becomes_known_after_a_read(tree: Tree) -> None:
    path = f"{ITEM}/assets/B04"
    assert unknown(tree.ops, path) == {"access"}
    sent = tree.ops.getattr(f"{path}/access", None)
    assert not unknown(tree.ops, path)
    assert entries(tree.ops, path)["access"] == sent


@pytest.mark.parametrize(
    "path", ["/?q=bad", "/?q=empty", "/?q=mine/cdse", f"{COLL}/?q=mine/@page"]
)
def test_query_entries_are_known(tree: Tree, path: str) -> None:
    assert not unknown(tree.ops, path)


def test_results_become_known_after_their_search(tree: Tree) -> None:
    path = "/?q=limit=1"
    waiting = {"count.txt", "context.json", "results.tsv", "results.geojson"}
    assert unknown(tree.ops, path) == waiting
    tree.ops.getattr(f"{path}/count.txt", None)
    assert not unknown(tree.ops, path)
