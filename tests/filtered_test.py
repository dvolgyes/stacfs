"""Query directories, filtered views, result links, and pages (§4.1, §5)."""

import json
from dataclasses import replace
from errno import EIO, ENOENT
from pathlib import Path

import pytest

from stacfs.backends.cursor import Cursor
from stacfs.backends.page import Page
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.nodes.link import Link
from stacfs.nodes.mount import Mount
from stacfs.nodes.source import Source
from stacfs.paths.reserved import RESULT_FILES
from stacfs.query.model import Query
from tests.nodes_test import ITEM, Backend, cat, ls, make, node

COLL = "/cdse/a%2Fb"


class Paged(Backend):
    """Five items of ``a/b`` in pages of two."""

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        self.searches += 1
        start = 0 if cursor is None else cursor.offset
        stop = min(start + 2, 5)
        items = tuple(
            ITEM | {"id": f"S2A_{n}", "collection": "a/b"} for n in range(start, stop)
        )
        return Page(items, Cursor(offset=stop) if stop < 5 else None, 5, "exact")


class Refusing(Backend):
    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        return Invalid("no search here")


@pytest.fixture
def mount(tmp_path: Path) -> Mount:
    return make(tmp_path, zips=False)


@pytest.fixture
def paged(tmp_path: Path) -> Mount:
    return using(make(tmp_path, zips=False), Paged())


def using(mount: Mount, backend: Backend) -> Mount:
    spec = mount.sources["cdse"].spec
    return replace(mount, sources=dict(mount.sources) | {"cdse": Source(spec, backend)})


def link(mount: Mount, path: str) -> str:
    found = node(mount, path)
    assert isinstance(found, Link), found
    return found.target


def errno(mount: Mount, path: str) -> int:
    with pytest.raises(StacError) as err:
        node(mount, path)
    return err.value.code


def test_collection_query_lists_files_then_links(mount: Mount) -> None:
    base = f"{COLL}/?q=limit=2"
    assert ls(mount, base) == [*RESULT_FILES, "S2A_1", "title", "@page"]
    assert link(mount, f"{base}/S2A_1") == "../S2A_1"
    assert errno(mount, f"{base}/%2Ehidden") == ENOENT
    assert errno(mount, f"{base}/nope") == ENOENT
    assert cat(mount, f"{base}/count.txt") == b"unknown\n"
    rows = cat(mount, f"{base}/results.tsv").decode().splitlines()
    assert [r.split("\t")[3] for r in rows[1:]] == ["S2A_1", "title"]


def test_status_sends_nothing_before_execution(mount: Mount) -> None:
    base = f"{COLL}/?q=mine:limit=1"
    backend = mount.sources["cdse"].backend
    assert isinstance(backend, Backend)
    before = backend.searches
    state = json.loads(cat(mount, f"{base}/status.json"))
    assert state["state"] == "pending"
    assert state["name"] == "mine"
    assert json.loads(cat(mount, f"{base}/filter.json"))["limit"] == 1
    assert backend.searches == before
    cat(mount, f"{base}/results.geojson")
    assert json.loads(cat(mount, f"{base}/status.json"))["state"] == "ok"
    cat(mount, f"{base}/context.json")
    assert backend.searches == before + 1


def test_provider_and_root_scope(mount: Mount) -> None:
    assert ls(mount, "/cdse/?q=limit=2") == [*RESULT_FILES, "a%2Fb", "other"]
    assert ls(mount, "/?q=limit=2") == [*RESULT_FILES, "cdse", "nbs"]
    rows = cat(mount, "/?q=limit=4/results.tsv").decode().splitlines()
    assert [r.split("\t")[1] for r in rows[1:]] == ["cdse", "cdse", "cdse", "nbs"]


def test_views_and_links(mount: Mount) -> None:
    assert ls(mount, "/?q=limit=2/cdse") == ["a%2Fb", "other"]
    assert ls(mount, "/?q=limit=2/cdse/a%2Fb") == ["S2A_1", "title", "@page"]
    assert link(mount, "/?q=limit=2/cdse/a%2Fb/S2A_1") == "../../../cdse/a%2Fb/S2A_1"
    nested = "/?q=limit=2/cdse/?q=ids=S2A_1/a%2Fb/S2A_1"
    assert link(mount, nested) == "../../../../cdse/a%2Fb/S2A_1"
    assert errno(mount, "/?q=limit=2/cdse/missing") == ENOENT


def test_view_hides_collections_outside_the_extent(mount: Mount) -> None:
    coll = mount.sources["cdse"].backend.collections()[0]
    extent = {"spatial": {"bbox": [[50, 50, 60, 60]]}}
    backend = Backend()
    backend.collections = lambda: (coll | {"extent": extent}, {"id": "other"})  # type: ignore[method-assign]
    shown = using(mount, backend)
    assert ls(shown, "/?q=bbox=0,0,1,1/cdse") == ["other"]
    assert ls(shown, "/?q=bbox=51,51,52,52/cdse") == ["a%2Fb", "other"]


def test_canonical_paging(paged: Mount) -> None:
    assert ls(paged, COLL)[-4:] == ["S2A_0", "S2A_1", "@next", "@page"]
    assert link(paged, f"{COLL}/@next") == "@page/0002"
    assert ls(paged, f"{COLL}/@page") == ["0001", "0002", "0003"]
    assert ls(paged, f"{COLL}/@page/0002") == ["S2A_2", "S2A_3", "@next", "@prev"]
    assert ls(paged, f"{COLL}/@page/0003") == ["S2A_4", "@prev"]
    assert link(paged, f"{COLL}/@page/0002/S2A_3") == "../../S2A_3"
    assert link(paged, f"{COLL}/@page/0002/@next") == "../0003"
    assert link(paged, f"{COLL}/@page/0002/@prev") == "../0001"
    assert errno(paged, f"{COLL}/@page/0002/S2A_0") == ENOENT
    assert errno(paged, f"{COLL}/@page/0004") == ENOENT
    assert errno(paged, f"{COLL}/@page/0003/@next") == ENOENT


def test_query_paging(paged: Mount) -> None:
    base = f"{COLL}/?q=limit=3"
    assert ls(paged, base)[len(RESULT_FILES) :] == ["S2A_0", "S2A_1", "@next", "@page"]
    assert ls(paged, f"{base}/@page") == ["0001", "0002"]
    assert ls(paged, f"{base}/@page/0002") == ["S2A_2", "@prev"]
    assert link(paged, f"{base}/@page/0002/S2A_2") == "../../../S2A_2"
    assert cat(paged, f"{base}/count.txt") == b"5\n"


def test_failures(mount: Mount) -> None:
    assert errno(mount, f"{COLL}/?q=sortby=-gsd/?q=sortby=gsd") == ENOENT
    refusing = using(mount, Refusing())
    assert errno(refusing, f"{COLL}/?q=limit=2/results.tsv") == EIO
    assert (
        json.loads(cat(refusing, f"{COLL}/?q=limit=2/status.json"))["state"] == "error"
    )
    assert errno(refusing, f"{COLL}/?q=limit=2/S2A_1") == EIO


def test_listed_page_directories_resolve_without_requests(paged: Mount) -> None:
    backend = paged.sources["cdse"].backend
    assert isinstance(backend, Backend)
    assert ls(paged, f"{COLL}/@page") == ["0001", "0002", "0003"]
    before = backend.searches
    node(paged, f"{COLL}/@page/0002")
    node(paged, f"{COLL}/@page/0003")
    assert backend.searches == before
    assert ls(paged, f"{COLL}/@page/0003") == ["S2A_4", "@prev"]


def test_unknown_count_lists_one_page_ahead_without_growing(tmp_path: Path) -> None:
    class Unknown(Paged):
        def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
            found = super().search(query, cursor)
            assert isinstance(found, Page)
            return replace(found, matched=None, kind="unknown")

    mount = using(make(tmp_path, zips=False), Unknown())
    assert ls(mount, f"{COLL}/@page") == ["0001", "0002"]
    node(mount, f"{COLL}/@page/0002")
    assert ls(mount, f"{COLL}/@page") == ["0001", "0002"]
    assert ls(mount, f"{COLL}/@page/0002") == ["S2A_2", "S2A_3", "@next", "@prev"]
    assert ls(mount, f"{COLL}/@page") == ["0001", "0002", "0003"]
