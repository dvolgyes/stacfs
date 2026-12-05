"""Backends: one contract for the STAC API and static catalogs, then each one's rules (§14)."""

import json
import time
from collections.abc import Callable, Mapping, Sequence
from errno import EIO
from pathlib import Path

import httpx2
import pytest

from stacfs.backends.api import Api
from stacfs.backends.cached import Cached
from stacfs.backends.capabilities import Capabilities
from stacfs.backends.cursor import Cursor
from stacfs.backends.detect import Detected
from stacfs.backends.items_url import items_url
from stacfs.backends.page import PAGE_SIZE, Page
from stacfs.backends.protocol import Backend
from stacfs.backends.search_body import search_body
from stacfs.backends.static import Static
from stacfs.config.lifetimes import Lifetimes
from stacfs.config.net import Net
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.net.fetcher import Fetcher
from stacfs.query.bounds import Bounds
from stacfs.query.box import Box
from stacfs.query.filter import Filter
from stacfs.query.model import Query
from stacfs.query.span import Span

API = "https://api.example/v1"
STATIC = "https://s.example/cat"
CORE = "https://api.stacspec.org/v1.0.0/core"
SEARCH = "https://api.stacspec.org/v1.0.0/item-search"
FILTER = "https://api.stacspec.org/v1.0.0/item-search#filter"
COUNTS = {"c1": 150, "c2": 1}

type Doc = dict[str, object]


def item(cid: str, n: int) -> Doc:
    return {
        "type": "Feature",
        "id": f"{cid}-i{n}",
        "collection": cid,
        "properties": {"datetime": "2026-01-01T00:00:00Z"},
        "links": [{"rel": "self", "href": f"./{cid}-i{n}.json"}],
        "assets": {"B04": {"href": "./B04.tif"}},
    }


def coll(cid: str, links: Sequence[Mapping[str, object]]) -> Doc:
    return {"type": "Collection", "id": cid, "links": list(links)}


class World:
    """An HTTP server for one logical catalog, as an API and as static files."""

    def __init__(self) -> None:
        self.files: dict[str, Doc] = {}
        self.reply: Mapping[str, object] | None = None
        self.seen: list[httpx2.Request] = []
        self.landing: Doc = {
            "type": "Catalog",
            "id": "api",
            "conformsTo": [CORE, SEARCH, FILTER],
            "links": [],
        }
        self.pages: dict[str, Doc] = {}
        children = []
        for cid, count in COUNTS.items():
            children.append({"rel": "child", "href": f"./{cid}/collection.json"})
            links = [
                {"rel": "item", "href": f"./{cid}-i{n}/{cid}-i{n}.json"}
                for n in range(count)
            ]
            self.files[f"{STATIC}/{cid}/collection.json"] = coll(cid, links)
            for n in range(count):
                self.files[f"{STATIC}/{cid}/{cid}-i{n}/{cid}-i{n}.json"] = item(cid, n)
                self.files[f"{API}/collections/{cid}/items/{cid}-i{n}"] = item(cid, n)
            self.files[f"{API}/collections/{cid}"] = coll(cid, [])
        self.files[f"{STATIC}/catalog.json"] = {
            "type": "Catalog",
            "id": "cat",
            "links": children,
        }
        self.files[f"{API}/collections"] = {
            "collections": [coll(c, []) for c in COUNTS],
            "links": [],
        }

    def __call__(self, req: httpx2.Request) -> httpx2.Response:
        self.seen.append(req)
        url = str(req.url)
        if url == API:
            return httpx2.Response(200, json=self.landing)
        if req.method == "POST" and url == f"{API}/search":
            if self.reply is not None:
                return httpx2.Response(200, json=dict(self.reply))
            return self.search(json.loads(req.content))
        if url in self.files:
            return httpx2.Response(200, json=self.files[url])
        return httpx2.Response(404)

    def search(self, body: Doc) -> httpx2.Response:
        cids = body.get("collections") or list(COUNTS)
        assert isinstance(cids, list)
        rows = [item(c, n) for c in cids for n in range(COUNTS[str(c)])]
        start = int(str(body.get("token", "0")))
        size = int(str(body["limit"]))
        page = rows[start : start + size]
        links = []
        if start + size < len(rows):
            links.append(
                {
                    "rel": "next",
                    "href": "./search",
                    "method": "POST",
                    "merge": True,
                    "body": {"token": str(start + size)},
                }
            )
        return httpx2.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": page,
                "links": links,
                "numberMatched": len(rows),
            },
        )


def links(world: World, url: str) -> list[object]:
    found = world.files[url]["links"]
    assert isinstance(found, list)
    return found


def make(world: World, *, net: Net | None = None) -> Fetcher:
    return Fetcher(
        httpx2.Client(transport=httpx2.MockTransport(world)), (), net or Net()
    )


def api(world: World, notes: list[str] | None = None) -> Api:
    return Api(make(world), API, log=(notes if notes is not None else []).append)


def static(world: World, notes: list[str] | None = None) -> Static:
    return Static(
        make(world),
        f"{STATIC}/catalog.json",
        log=(notes if notes is not None else []).append,
    )


Factory = Callable[[World], Backend]
KINDS = pytest.mark.parametrize("factory", [api, static], ids=["api", "static"])


def ids(page: Page | Invalid) -> list[object]:
    assert isinstance(page, Page), page
    return [i["id"] for i in page.items]


def walk(backend: Backend, query: Query) -> list[object]:
    found: list[object] = []
    cursor: Cursor | None = None
    for _ in range(10):
        page = backend.search(query, cursor)
        found += ids(page)
        assert isinstance(page, Page)
        cursor = page.cursor
        if cursor is None:
            return found
    raise AssertionError("no end")


IN_C1 = Query(bounds=Bounds(collections=frozenset({"c1"})))


@KINDS
def test_contract_root_and_collections(factory: Factory) -> None:
    backend = factory(World())
    assert backend.root()["type"] == "Catalog"
    assert [c["id"] for c in backend.collections()] == ["c1", "c2"]
    found = backend.collection("c2")
    assert found is not None
    assert found["id"] == "c2"
    assert backend.collection("nope") is None


@KINDS
def test_contract_item_by_id(factory: Factory) -> None:
    backend = factory(World())
    found = backend.item("c1", "c1-i7")
    assert found is not None
    assert found["id"] == "c1-i7"
    home = f"{STATIC}/c1/c1-i7" if factory is static else f"{API}/collections/c1/items"
    assert found["assets"] == {"B04": {"href": f"{home}/B04.tif"}}
    assert backend.item("c1", "nope") is None
    assert backend.item("nope", "c1-i7") is None


@KINDS
def test_contract_first_page_and_walk(factory: Factory) -> None:
    backend = factory(World())
    first = backend.search(IN_C1, None)
    assert ids(first) == [f"c1-i{n}" for n in range(PAGE_SIZE)]
    assert isinstance(first, Page)
    assert (first.matched, first.kind) == (150, "exact")
    assert first.cursor is not None
    assert walk(backend, IN_C1) == [f"c1-i{n}" for n in range(150)]
    assert walk(backend, Query()) == [*(f"c1-i{n}" for n in range(150)), "c2-i0"]


def test_api_landing_with_trailing_slash() -> None:
    world = World()
    landing = world.landing
    world.landing = {}
    world.files[f"{API}/"] = landing
    world.files.pop(API, None)

    def handler(req: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(404) if str(req.url) == API else world(req)

    backend = Api(
        Fetcher(httpx2.Client(transport=httpx2.MockTransport(handler)), (), Net()),
        API + "/",
    )
    assert backend.capabilities() == Capabilities(core=True, search=True, filter=True)
    backend.root()
    assert [str(r.url) for r in world.seen] == [f"{API}/"]


def test_api_collections_paging_rules() -> None:
    world = World()
    world.files[f"{API}/collections"] = {
        "collections": [coll("c1", []), {"id": 5}, "x"],
        "links": [{"rel": "next", "href": "?page=2"}],
    }
    world.files[f"{API}/collections?page=2"] = {
        "collections": [coll("c1", []), coll("c2", [])],
        "links": [{"rel": "next", "href": "https://evil.example/c"}],
    }
    notes: list[str] = []
    assert [c["id"] for c in api(world, notes).collections()] == ["c1", "c2"]
    assert any("listed twice" in n for n in notes)
    assert any("another origin" in n and "evil.example" in n for n in notes)


def test_api_collections_cycle_and_page_limit() -> None:
    world = World()
    links(world, f"{API}/collections").append({"rel": "next", "href": "./collections"})
    assert len(api(world).collections()) == 2
    links(world, f"{API}/collections")[0] = {
        "rel": "next",
        "href": "./collections?p=1",
    }
    world.files[f"{API}/collections?p=1"] = {
        "collections": [],
        "links": [{"rel": "next", "href": "./collections?p=2"}],
    }
    world.files[f"{API}/collections?p=2"] = {
        "collections": [],
        "links": [{"rel": "next", "href": "./collections?p=3"}],
    }
    notes: list[str] = []
    found = Api(make(world), API, pages=2, log=notes.append).collections()
    assert len(found) == 2
    assert notes == ["collections: more than 2 pages; the rest is not listed"]


def test_api_item_with_another_id_is_none() -> None:
    world = World()
    world.files[f"{API}/collections/c1/items/x"] = item("c1", 1)
    assert api(world).item("c1", "x") is None


def test_api_quotes_ids_in_paths() -> None:
    world = World()
    api(world).item("a/b", "c d")
    assert world.seen[-1].url.raw_path == b"/v1/collections/a%2Fb/items/c%20d"


def reply_with(doc: Mapping[str, object]) -> World:
    world = World()
    world.reply = doc
    return world


@pytest.mark.parametrize(
    ("doc", "matched", "kind"),
    [
        ({"numberMatched": 7}, 7, "exact"),
        ({"context": {"matched": 9}}, 9, "estimate"),
        ({"numberMatched": True}, None, "unknown"),
        ({}, None, "unknown"),
    ],
)
def test_api_counts(doc: Mapping[str, object], matched: int | None, kind: str) -> None:
    page = api(reply_with({"features": [item("c1", 0)], **doc})).search(IN_C1, None)
    assert isinstance(page, Page)
    assert (page.matched, page.kind) == (matched, kind)


def test_api_next_link_to_another_origin_ends_with_a_note() -> None:
    doc = {
        "features": [item("c1", 0)],
        "links": [{"rel": "next", "href": "https://evil.example/s"}],
    }
    page = api(reply_with(doc)).search(IN_C1, None)
    assert isinstance(page, Page)
    assert page.cursor is None
    assert "evil.example" in page.notes[0]


def test_api_next_link_on_another_port_is_refused() -> None:
    doc = {
        "features": [item("c1", 0)],
        "links": [{"rel": "next", "href": "https://api.example:8443/v1/search"}],
    }
    page = api(reply_with(doc)).search(IN_C1, None)
    assert isinstance(page, Page)
    assert page.cursor is None


def test_api_empty_page_ends_the_walk() -> None:
    doc = {"features": [], "links": [{"rel": "next", "href": "./search?token=x"}]}
    page = api(reply_with(doc)).search(IN_C1, None)
    assert page == Page(())


def test_api_get_next_link_is_used_as_given() -> None:
    doc = {
        "features": [item("c1", 0)],
        "links": [{"rel": "next", "href": "./search?token=next:abc"}],
    }
    page = api(reply_with(doc)).search(IN_C1, None)
    assert isinstance(page, Page)
    assert page.cursor == Cursor(f"{API}/search?token=next:abc")


def test_api_post_next_link_without_merge_replaces_the_body() -> None:
    doc = {
        "features": [item("c1", 0)],
        "links": [
            {"rel": "next", "href": "./search", "method": "post", "body": {"t": 1}}
        ],
    }
    page = api(reply_with(doc)).search(IN_C1, None)
    assert isinstance(page, Page)
    assert page.cursor == Cursor(f"{API}/search", "POST", '{"t":1}')


def test_api_without_item_search_uses_the_items_endpoint() -> None:
    world = World()
    world.landing["conformsTo"] = [CORE]
    query = Query(bounds=Bounds(collections=frozenset({"c1"})), limit=5)
    world.files[f"{API}/collections/c1/items?limit=5"] = {"features": [item("c1", 0)]}
    assert ids(api(world).search(query, None)) == ["c1-i0"]
    assert isinstance(api(world).search(Query(), None), Invalid)
    with_filter = Query(
        bounds=query.bounds, filters=(Filter("eo:cloud_cover", "lt", 5),)
    )
    assert isinstance(api(world).search(with_filter, None), Invalid)


def test_api_items_endpoint_501_has_no_items() -> None:
    world = World()
    world.landing["conformsTo"] = [CORE]

    def handler(req: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(501) if "/items" in str(req.url) else world(req)

    backend = Api(
        Fetcher(httpx2.Client(transport=httpx2.MockTransport(handler)), (), Net()), API
    )
    assert backend.search(IN_C1, None) == Page(())


def test_api_server_error_is_raised() -> None:
    def handler(req: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500)

    backend = Api(
        Fetcher(
            httpx2.Client(transport=httpx2.MockTransport(handler)), (), Net(retries=0)
        ),
        API,
    )
    with pytest.raises(StacError) as err:
        backend.collection("c1")
    assert err.value.code == EIO


CLOUD = Filter("eo:cloud_cover", "lt", 20)
FULL = Capabilities(
    core=True, search=True, filter=True, query=True, sort=True, fields=True
)


@pytest.mark.parametrize(
    ("query", "caps", "expected"),
    [
        (
            Query(filters=(CLOUD,)),
            FULL,
            {"filter-lang": "cql2-json", "filter": CLOUD.tree()},
        ),
        (
            Query(cql2=(("cql2-text", "a = 1"),), filters=(CLOUD,)),
            FULL,
            {"filter-lang": "cql2-text", "filter": "(a = 1) AND " + CLOUD.text()},
        ),
        (
            Query(filters=(CLOUD, Filter("eo:cloud_cover", "ge", 2))),
            Capabilities(search=True, query=True),
            {"query": {"eo:cloud_cover": {"lt": 20, "gte": 2}}},
        ),
        (
            Query(sortby=(("datetime", "desc"),)),
            FULL,
            {"sortby": [{"field": "datetime", "direction": "desc"}]},
        ),
        (Query(limit=7), FULL, {"limit": 7}),
    ],
)
def test_search_body(
    query: Query, caps: Capabilities, expected: Mapping[str, object]
) -> None:
    found = search_body(query, caps, 100)
    assert isinstance(found, dict)
    assert {"limit": 100, **expected} == found


@pytest.mark.parametrize(
    ("query", "caps"),
    [
        (Query(filters=(CLOUD,)), Capabilities(search=True)),
        (Query(cql2=(("cql2-text", "a = 1"),)), Capabilities(search=True, query=True)),
        (Query(cql2=(("cql2-text", "a = 1"), ("cql2-json", "{}"))), FULL),
        (Query(sortby=(("datetime", "desc"),)), Capabilities(search=True)),
        (Query(extra=(("fields", "{}"),)), Capabilities(search=True)),
        (Query(conflicts=("sortby given twice",)), FULL),
    ],
)
def test_search_body_refused(query: Query, caps: Capabilities) -> None:
    assert isinstance(search_body(query, caps, 100), Invalid)


def test_capabilities_parse() -> None:
    caps = Capabilities.parse(
        [
            "https://api.stacspec.org/v1.0.0-rc.2/core",
            "https://api.stacspec.org/v1.0.0/item-search#sort",
            "https://api.stacspec.org/v1.0.0/item-search#fields",
            "https://api.stacspec.org/v1.0.0/item-search#query",
            "http://www.opengis.net/spec/ogcapi-features-1/1.0/conf/core",
            5,
        ]
    )
    assert caps == Capabilities(
        core=True, sort=True, fields=True, query=True, items=True
    )
    assert Capabilities.parse(None) == Capabilities()


def test_static_local_root_keeps_only_remote_links(tmp_path: Path) -> None:
    root = tmp_path / "catalog.json"
    root.write_text(
        json.dumps(
            {
                "type": "Catalog",
                "id": "x",
                "links": [
                    {"rel": "child", "href": "./local/collection.json"},
                    {"rel": "child", "href": f"{STATIC}/c2/collection.json"},
                ],
            }
        )
    )
    backend = Static(make(World()), root)
    assert [c["id"] for c in backend.collections()] == ["c2"]
    assert backend.item("c2", "c2-i0") is not None


def test_static_local_root_errors(tmp_path: Path) -> None:
    for name, text, code in (
        ("missing.json", None, 2),
        ("big.json", "{}" + " " * 50, EIO),
        ("list.json", "[]", EIO),
        ("bad.json", "{", EIO),
    ):
        path = tmp_path / name
        if text is not None:
            path.write_text(text)
        with pytest.raises(StacError) as err:
            Static(make(World()), path, limit=20).root()
        assert err.value.code == code


def test_static_root_must_be_catalog_or_collection() -> None:
    world = World()
    world.files[f"{STATIC}/catalog.json"] = item("c1", 0)
    with pytest.raises(StacError) as err:
        static(world).root()
    assert err.value.code == EIO


def test_static_collection_root_is_one_collection() -> None:
    world = World()
    backend = Static(make(world), f"{STATIC}/c2/collection.json")
    assert [c["id"] for c in backend.collections()] == ["c2"]
    assert ids(backend.search(Query(), None)) == ["c2-i0"]


def test_static_nested_catalogs_and_duplicates() -> None:
    world = World()
    links(world, f"{STATIC}/catalog.json").extend(
        [
            {"rel": "child", "href": "./again/collection.json"},
            {"rel": "child", "href": "./missing.json"},
            {"rel": "item", "href": "./loose.json"},
        ]
    )
    world.files[f"{STATIC}/again/collection.json"] = coll(
        "c2", [{"rel": "item", "href": "../c1/c1-i0/c1-i0.json"}]
    )
    links(world, f"{STATIC}/c2/collection.json").append(
        {"rel": "child", "href": "./sub/catalog.json"}
    )
    world.files[f"{STATIC}/c2/sub/catalog.json"] = {
        "type": "Catalog",
        "id": "sub",
        "links": [{"rel": "item", "href": "../../c1/c1-i3/c1-i3.json"}],
    }
    notes: list[str] = []
    backend = static(world, notes)
    assert [c["id"] for c in backend.collections()] == ["c1", "c2"]
    page = backend.search(Query(bounds=Bounds(collections=frozenset({"c2"}))), None)
    assert ids(page) == ["c2-i0", "c1-i3"]
    assert any("found twice" in n for n in notes)
    assert any("missing.json" in n for n in notes)


def test_static_walk_limit_is_noted() -> None:
    notes: list[str] = []
    backend = Static(make(World()), f"{STATIC}/catalog.json", scan=1, log=notes.append)
    assert [c["id"] for c in backend.collections()] == ["c1"]
    assert any("more than 1 catalogs" in n for n in notes)


def test_static_item_lookup_uses_the_layout_then_the_index() -> None:
    world = World()
    backend = static(world)
    backend.collections()
    before = len(world.seen)
    assert backend.item("c1", "c1-i149") is not None
    assert len(world.seen) == before + 1
    world.files[f"{STATIC}/c1/elsewhere.json"] = item("c1", 900)
    links(world, f"{STATIC}/c1/collection.json").append(
        {"rel": "item", "href": "./elsewhere.json"}
    )
    fresh = static(world)
    assert fresh.item("c1", "c1-i900") is not None
    before = len(world.seen)
    assert fresh.item("c1", "c1-i900") is not None
    assert len(world.seen) == before + 1


def test_static_search_evaluates_ids_and_refuses_the_rest() -> None:
    backend = static(World())
    page = backend.search(Query(bounds=Bounds(ids=frozenset({"c1-i5", "c2-i0"}))), None)
    assert ids(page) == ["c1-i5", "c2-i0"]
    assert isinstance(page, Page)
    assert (page.matched, page.kind) == (None, "unknown")
    for query in (
        Query(filters=(CLOUD,)),
        Query(limit=1, conflicts=("x",)),
        Query(bounds=Bounds(ids=frozenset({"a"})), sortby=(("a", "asc"),)),
    ):
        assert isinstance(backend.search(query, None), Invalid)


def test_static_item_gets_its_collection() -> None:
    world = World()
    doc = item("c1", 0)
    del doc["collection"]
    world.files[f"{STATIC}/c1/c1-i0/c1-i0.json"] = doc
    found = static(world).item("c1", "c1-i0")
    assert found is not None
    assert found["collection"] == "c1"


def test_items_url_parameters() -> None:
    span = Span.parse("2026-01-01T00:00:00Z/..")
    assert isinstance(span, Span)
    bounds = Bounds(
        collections=frozenset({"a b"}), bbox=Box((1.0, 2.0, 3.5, 4.0)), span=span
    )
    url = items_url(Query(bounds=bounds), API, 100)
    assert (
        url
        == f"{API}/collections/a%20b/items?limit=100&bbox=1%2C2%2C3.5%2C4&datetime="
        + "2026-01-01T00%3A00%3A00Z%2F.."
    )


def detected(world: World, target: str | Path) -> Detected:
    fetcher = make(world)
    return Detected(
        target, lambda url: Api(fetcher, url), lambda root: Static(fetcher, root)
    )


def test_detected_api_and_static() -> None:
    world = World()
    assert isinstance(detected(world, API).backend(), Api)
    world.seen.clear()
    found = detected(world, f"{STATIC}/catalog.json")
    assert isinstance(found.backend(), Static)
    assert [c["id"] for c in found.collections()] == ["c1", "c2"]
    assert found.capabilities() == Capabilities()
    assert found.collection("c2") is not None
    assert found.item("c2", "c2-i0") is not None
    assert ids(found.search(Query(bounds=Bounds(collections=frozenset({"c2"}))), None))
    assert found.root()["id"] == "cat"


def test_detected_local_file_is_static(tmp_path: Path) -> None:
    root = tmp_path / "catalog.json"
    root.write_text(json.dumps({"type": "Catalog", "id": "x", "links": []}))
    assert isinstance(detected(World(), root).backend(), Static)


def test_detected_refuses_other_roots_once() -> None:
    world = World()
    world.files[f"{STATIC}/x.json?key=s"] = item("c1", 0)
    found = detected(world, f"{STATIC}/x.json?key=s")
    for _ in range(2):
        with pytest.raises(StacError) as err:
            found.root()
        assert err.value.code == EIO
        assert "key=REDACTED" in err.value.message
    assert len(world.seen) == 1


def test_detected_failure_is_retried() -> None:
    world = World()
    found = detected(world, f"{STATIC}/late.json")
    with pytest.raises(StacError):
        found.backend()
    world.files[f"{STATIC}/late.json"] = {"type": "Catalog", "id": "late", "links": []}
    assert isinstance(found.backend(), Static)


class Counting:
    """A backend that counts calls and serves a fixed catalog."""

    def __init__(self, inner: Backend) -> None:
        self.inner = inner
        self.calls: list[str] = []

    def root(self) -> Doc:
        self.calls.append("root")
        return self.inner.root()

    def capabilities(self) -> Capabilities:
        self.calls.append("capabilities")
        return self.inner.capabilities()

    def collections(self) -> tuple[Doc, ...]:
        self.calls.append("collections")
        return self.inner.collections()

    def collection(self, cid: str) -> Doc | None:
        self.calls.append(f"collection {cid}")
        return self.inner.collection(cid)

    def item(self, cid: str, iid: str) -> Doc | None:
        self.calls.append(f"item {cid} {iid}")
        return self.inner.item(cid, iid)

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        self.calls.append("search")
        return self.inner.search(query, cursor)

    def queryables(self, cid: str | None) -> Doc | None:
        self.calls.append(f"queryables {cid}")
        return self.inner.queryables(cid)


def test_cached_keeps_documents_and_absence() -> None:
    inner = Counting(api(World()))
    cached = Cached(inner, Lifetimes())
    for _ in range(2):
        assert cached.root()["id"] == "api"
        assert cached.capabilities().search
        assert len(cached.collections()) == 2
        assert cached.collection("c1") is not None
        assert cached.collection("nope") is None
        assert cached.item("c1", "c1-i0") is not None
        assert cached.item("c1", "nope") is None
    assert sorted(inner.calls) == sorted(
        [
            "root",
            "capabilities",
            "collections",
            "collection c1",
            "collection nope",
            "item c1 c1-i0",
            "item c1 nope",
        ]
    )


def test_cached_items_expire() -> None:
    inner = Counting(api(World()))
    cached = Cached(inner, Lifetimes(item=0.0))
    cached.item("c1", "c1-i0")
    time.sleep(0.01)
    cached.item("c1", "c1-i0")
    assert inner.calls.count("item c1 c1-i0") == 2


def test_cached_search_fills_the_item_cache_without_fields() -> None:
    inner = Counting(api(World()))
    cached = Cached(inner, Lifetimes())
    page = cached.search(IN_C1, None)
    assert isinstance(page, Page)
    assert cached.item("c1", "c1-i5") == page.items[5]
    assert not any(c.startswith("item") for c in inner.calls)
    world = World()
    world.landing["conformsTo"] = [CORE, SEARCH, FILTER, f"{SEARCH}#fields"]
    inner = Counting(api(world))
    cached = Cached(inner, Lifetimes())
    query = Query(bounds=IN_C1.bounds, extra=(("fields", '{"include":["id"]}'),))
    assert isinstance(cached.search(query, None), Page)
    cached.item("c1", "c1-i5")
    assert "item c1 c1-i5" in inner.calls
    assert isinstance(
        cached.search(Query(filters=(CLOUD,), sortby=(("a", "asc"),)), None), Invalid
    )


QUERYABLES: Doc = {
    "$schema": "https://json-schema.org/draft/2019-09/schema",
    "type": "object",
    "properties": {"eo:cloud_cover": {"type": "number"}},
}


def test_api_queryables_of_the_api_and_of_a_collection() -> None:
    world = World()
    world.files[f"{API}/queryables"] = QUERYABLES
    world.files[f"{API}/collections/a%2Fb/queryables"] = QUERYABLES | {"title": "ab"}
    backend = api(world)
    assert backend.queryables(None) == QUERYABLES
    assert backend.queryables("a/b") == QUERYABLES | {"title": "ab"}
    assert backend.queryables("c1") is None


def test_detected_passes_queryables_through() -> None:
    world = World()
    world.files[f"{API}/queryables"] = QUERYABLES
    assert detected(world, API).queryables(None) == QUERYABLES
    world.seen.clear()
    assert detected(world, f"{STATIC}/catalog.json").queryables(None) is None
    assert all("queryables" not in str(r.url) for r in world.seen)


def test_cached_keeps_queryables_and_their_absence() -> None:
    world = World()
    world.files[f"{API}/queryables"] = QUERYABLES
    inner = Counting(api(world))
    cached = Cached(inner, Lifetimes())
    for _ in range(2):
        assert cached.queryables(None) == QUERYABLES
        assert cached.queryables("c1") is None
    assert inner.calls == ["queryables None", "queryables c1"]
