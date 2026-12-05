"""Nodes of the direct mapping: root, providers, collections, items, assets (§3, §4, §7, §8)."""

from dataclasses import replace
from errno import EIO, ENOENT
from pathlib import Path
from typing import IO

import pytest

from stacfs.backends.capabilities import Capabilities
from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.page import Page
from stacfs.config.search import Search
from stacfs.data.blocks import Blocks
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.errorlog import ErrorLog
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.names.registry import Names
from stacfs.net.window import Window
from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.payload import Payload
from stacfs.nodes.resolve import resolve
from stacfs.nodes.source import Source
from stacfs.paths.parse import parse
from stacfs.providers.spec import Spec
from stacfs.query.model import Query
from stacfs.results.registry import Results

TIF = "https://data.example/x/B04.tif"
ZIP = (
    "https://download.dataspace.copernicus.eu/odata/v1/"
    "Products(1765043e-0a90-53e1-b0ca-931e3dee10db)/$value"
)
DATA = bytes(range(256)) * 400

ITEM: Doc = {
    "type": "Feature",
    "id": "S2A_1",
    "bbox": [1, 2, 3, 4],
    "properties": {"eo:cloud_cover": 12.4, "datetime": "2024-01-01T00:00:00Z"},
    "assets": {
        "B04": {
            "href": TIF + "?sig=secret",
            "type": "image/tiff",
            "file:size": len(DATA),
        },
        "Product": {"href": ZIP, "type": "application/zip"},
        "B08": {
            "href": "s3://eodata/x/B08.jp2",
            "alternate": {"https": {"href": TIF}},
        },
        "nohref": {"type": "image/png"},
    },
    "links": [],
}
COLL: Doc = {
    "type": "Collection",
    "id": "a/b",
    "title": "T",
    "summaries": {"gsd": [10]},
    "assets": {"thumb": {"href": TIF, "type": "image/tiff"}},
}


class Backend:
    """A source with one collection and two items."""

    searches: int

    def __init__(self) -> None:
        self.searches = 0

    def root(self) -> Doc:
        return {"id": "root", "conformsTo": ["https://api.stacspec.org/v1.0.0/core"]}

    def capabilities(self) -> Capabilities:
        return Capabilities(core=True)

    def collections(self) -> tuple[Doc, ...]:
        return (COLL, {"id": "other", "title": "Nice"})

    def collection(self, cid: str) -> Doc | None:
        found: dict[str, Doc] = {"a/b": COLL, "other": {"id": "other"}}
        return found.get(cid)

    def item(self, cid: str, iid: str) -> Doc | None:
        if cid != "a/b":
            return None
        found: dict[str, Doc] = {"S2A_1": ITEM, "title": ITEM | {"id": "title"}}
        return found.get(iid)

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        self.searches += 1
        return Page((ITEM, {"id": "title"}, {"id": ".hidden"}))


class Remote:
    """Answers ranges from ``DATA``."""

    def read(self, url: str, window: Window) -> bytes | None:
        assert url.startswith(TIF)
        return DATA[window.start : window.stop]

    def size(self, url: str) -> int | None:
        return len(DATA)

    def download(self, url: str, sink: IO[bytes], limit: int) -> int:
        raise AssertionError(url)


@pytest.fixture
def mount(tmp_path: Path) -> Mount:
    return make(tmp_path, zips=False)


def make(tmp_path: Path, *, zips: bool) -> Mount:
    remote = Remote()
    reader = Reader(
        remote,
        Blocks.sized(1 << 20),
        Spool(tmp_path, remote, size=1 << 20, largest=1 << 20),
        ttl=60.0,
    )
    sources = {
        "cdse": Source(
            Spec("copernicus_dataspace", "https://x/", api=True), Backend(), "https"
        ),
        "nbs": Source(Spec("nbs", "https://y/", titles=True), Backend()),
    }
    meta = {"help.md": lambda: b"help\n"}
    results = Results(Search(), ttl=60.0)
    return Mount(sources, Names(), reader, meta, ErrorLog(), results, zips)


def node(mount: Mount, path: str) -> Node:
    return resolve(mount, parse(path, frozenset(mount.sources)))


def ls(mount: Mount, path: str) -> list[str]:
    found = node(mount, path)
    assert isinstance(found, Folder), found
    return list(found.names())


def cat(mount: Mount, path: str) -> bytes:
    found = node(mount, path)
    assert isinstance(found, Blob), found
    return found.data


def test_root_and_meta(mount: Mount) -> None:
    assert ls(mount, "/") == [".stac", "cdse", "nbs"]
    assert ls(mount, "/.stac") == ["help.md"]
    assert cat(mount, "/.stac/help.md") == b"help\n"


def test_provider(mount: Mount) -> None:
    assert ls(mount, "/cdse") == ["catalog.json", "conformance.txt", "a%2Fb", "other"]
    assert (
        cat(mount, "/cdse/conformance.txt") == b"https://api.stacspec.org/v1.0.0/core\n"
    )
    assert ls(mount, "/nbs") == ["catalog.json", "T", "Nice"]
    assert b'"id": "root"' in cat(mount, "/nbs/catalog.json")
    assert ls(mount, "/nbs/Nice") == ls(mount, "/cdse/other")


def test_collection_precedence(mount: Mount) -> None:
    assert ls(mount, "/cdse/a%2Fb") == [
        "collection.json",
        "summaries",
        "assets",
        "type",
        "id",
        "title",
        "S2A_1",
        "%2Ehidden",
        "@page",
    ]
    assert cat(mount, "/cdse/a%2Fb/summaries/gsd.json") == b"[\n  10\n]\n"
    assert ls(mount, "/cdse/a%2Fb/assets/thumb") == [
        "asset.json",
        "href",
        "type",
        "size",
        "access",
        "data.tif",
    ]


def test_collection_with_a_title_hides_an_item(mount: Mount) -> None:
    assert cat(mount, "/cdse/a%2Fb/title") == b"T\n"


def test_item(mount: Mount) -> None:
    base = "/cdse/a%2Fb/S2A_1"
    assert ls(mount, base) == [
        "item.json",
        "properties",
        "assets",
        "B04.tif",
        "B08.jp2",
        "nohref.png",
        "type",
        "id",
        "bbox.json",
        "links.json",
    ]
    assert cat(mount, f"{base}/properties/eo:cloud_cover") == b"12.4\n"
    assert b"secret" not in cat(mount, f"{base}/item.json")
    assert ls(mount, f"{base}/assets") == ["B04", "B08", "nohref"]
    assert cat(mount, f"{base}/assets/B04/href") == f"{TIF}?sig=REDACTED\n".encode()
    assert cat(mount, f"{base}/assets/B04/size") == f"{len(DATA)}\n".encode()
    assert cat(mount, f"{base}/assets/B04/access") == b"range\n"


def test_data_files(mount: Mount) -> None:
    base = "/cdse/a%2Fb/S2A_1"
    tif = node(mount, f"{base}/B04.tif")
    assert tif == Payload(TIF + "?sig=secret", len(DATA))
    assert node(mount, f"{base}/assets/B08/data.jp2") == Payload(TIF, len(DATA))
    with pytest.raises(StacError) as err:
        node(mount, f"{base}/nohref.png")
    assert err.value.code == ENOENT


@pytest.mark.parametrize(
    "path",
    [
        "/cdse/a%2Fb/S2A_1/Product.zip",
        "/cdse/a%2Fb/S2A_1/assets/Product",
        "/cdse/a%2Fb/S2A_1/assets/Product/data.zip",
        "/cdse/a%2Fb/S2A_1/properties/nope",
        "/cdse/a%2Fb/S2A_1/item.json/x",
        "/cdse/a%2Fb/missing",
        "/cdse/missing",
        "/cdse/a%2Fb/collection.json/x",
        "/cdse/a%2Fb/@next",
        "/.stac/nope",
    ],
)
def test_missing(mount: Mount, path: str) -> None:
    with pytest.raises(StacError) as err:
        node(mount, path)
    assert err.value.code == ENOENT


def test_ondemand_zip_with_the_flag(tmp_path: Path) -> None:
    mount = make(tmp_path, zips=True)
    base = "/cdse/a%2Fb/S2A_1"
    assert "Product.zip" in ls(mount, base)
    assert "Product" in ls(mount, f"{base}/assets")


def test_unlistable_collection_is_eio(mount: Mount) -> None:
    class Refusing(Backend):
        def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
            return Invalid("no search")

    sources = dict(mount.sources) | {
        "cdse": Source(Spec("cdse", "https://x/", api=True), Refusing())
    }
    other = replace(mount, sources=sources)
    with pytest.raises(StacError) as err:
        ls(other, "/cdse/a%2Fb")
    assert err.value.code == EIO
