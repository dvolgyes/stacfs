"""Slim result pages through the ``fields`` extension, and full items for geojson (§5.4)."""

import json
from pathlib import Path

from stacfs.backends.capabilities import Capabilities
from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.page import Page
from stacfs.config.search import Search
from stacfs.invalid import Invalid
from stacfs.query.bounds import Bounds
from stacfs.query.model import Query
from stacfs.results.merge import Hit
from stacfs.results.registry import Results
from stacfs.results.slim import slim
from stacfs.results.whole import whole
from tests.fakes import Backend, cat, make, using

CAPS = Capabilities(core=True, search=True, fields=True)
SHAPE: Doc = {"type": "Polygon", "coordinates": []}


class Seen(Backend):
    """A source that records the queries of its searches and item reads."""

    caps: Capabilities
    found: dict[str, Doc]
    queries: list[Query]
    reads: list[tuple[str, str]]

    def __init__(self, caps: Capabilities = CAPS, *docs: Doc) -> None:
        super().__init__()
        self.caps = caps
        self.found = {str(d["id"]): d for d in docs}
        self.queries = []
        self.reads = []

    def capabilities(self) -> Capabilities:
        return self.caps

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        self.queries.append(query)
        ids = query.bounds.ids or frozenset()
        return Page(tuple(d for i, d in self.found.items() if i in ids))

    def item(self, cid: str, iid: str) -> Doc | None:
        self.reads.append((cid, iid))
        return {"id": iid, "collection": cid, "geometry": SHAPE}


def fields(query: Query) -> object:
    return json.loads(dict(query.extra)["fields"])


def test_a_fields_server_gets_only_the_used_fields() -> None:
    backend = Seen()
    query = Query(sortby=(("properties.eo:cloud_cover", "asc"),))
    _ = slim(backend, ("platform", "gsd", "proj:code"), query, None)
    assert fields(backend.queries[0]) == {
        "include": [
            "id",
            "collection",
            "properties.datetime",
            "properties.platform",
            "properties.gsd",
            "properties.proj:code",
            "properties.proj:epsg",
            "assets",
            "properties.eo:cloud_cover",
            "eo:cloud_cover",
        ],
        "exclude": ["geometry", "bbox", "links"],
    }


def test_assets_stay_out_without_the_gsd_column() -> None:
    backend = Seen()
    _ = slim(backend, ("platform",), Query(), None)
    assert fields(backend.queries[0]) == {
        "include": ["id", "collection", "properties.datetime", "properties.platform"],
        "exclude": ["geometry", "bbox", "links", "assets"],
    }


def test_a_query_with_its_own_fields_or_a_server_without_fields_is_sent_as_is() -> None:
    own = Query(extra=(("fields", '{"include":["id"]}'),))
    plain = Seen(Capabilities(core=True, search=True))
    _ = slim(plain, ("gsd",), Query(), None)
    mine = Seen()
    _ = slim(mine, ("gsd",), own, None)
    assert plain.queries == [Query()]
    assert mine.queries == [own]


def test_result_sets_search_slim() -> None:
    backend = Seen()
    _ = Results(Search(), ttl=60.0).get("p", backend, Query()).head()
    assert "fields" in dict(backend.queries[0].extra)


def test_geojson_items_come_from_one_ids_search_then_item_reads() -> None:
    a1: Doc = {"id": "a1", "collection": "c", "geometry": SHAPE, "assets": {}}
    slimmed = Seen(CAPS, a1)
    plain = Seen(Capabilities(core=True, search=True))
    other: Doc = {"id": "o", "collection": "c"}
    hits: list[Hit] = [
        ("p", {"id": "a1", "collection": "c"}),
        ("q", other),
        ("p", {"id": "a2", "collection": "c"}),
    ]
    assert whole({"p": slimmed, "q": plain}, Query(), hits) == [
        a1,
        other,
        {"id": "a2", "collection": "c", "geometry": SHAPE},
    ]
    assert [q.bounds for q in slimmed.queries] == [
        Bounds(collections=frozenset({"c"}), ids=frozenset({"a1", "a2"}))
    ]
    assert not slimmed.queries[0].extra
    assert slimmed.reads == [("c", "a2")]
    assert plain.queries == plain.reads == []


def test_a_query_with_its_own_fields_keeps_its_items() -> None:
    backend = Seen()
    own = Query(extra=(("fields", '{"include":["id"]}'),))
    hits: list[Hit] = [("p", {"id": "a1", "collection": "c"})]
    assert whole({"p": backend}, own, hits) == [hits[0][1]]
    assert backend.queries == backend.reads == []


class Slimmed(Seen):
    """A fields server whose result pages hold one slim item."""

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        if query.bounds.ids is None:
            self.queries.append(query)
            return Page(({"id": "a1", "collection": "a/b"},))
        return super().search(query, cursor)


def test_results_geojson_holds_full_items(tmp_path: Path) -> None:
    a1: Doc = {"id": "a1", "collection": "a/b", "geometry": SHAPE}
    mount = using(make(tmp_path), Slimmed(CAPS, a1))
    found = json.loads(cat(mount, "/cdse/?q=limit=1/results.geojson"))
    assert found["features"] == [a1]
