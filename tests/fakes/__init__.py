"""Shared fakes: a two-provider mount over in-memory backends and helpers to walk it."""

import json
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from stacfs.backends.capabilities import Capabilities
from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.page import Page
from stacfs.config.search import Search
from stacfs.data.blocks import Blocks
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.errorlog import ErrorLog
from stacfs.invalid import Invalid
from stacfs.names.registry import Names
from stacfs.net.measure import Measure
from stacfs.net.reach import Reach
from stacfs.net.sink import Sink
from stacfs.net.window import Window
from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.packed import Packed
from stacfs.nodes.resolve import resolve
from stacfs.nodes.source import Source
from stacfs.paths.parse import parse
from stacfs.paths.reserved import LLMS, LOG, META
from stacfs.products.tree import Lister
from stacfs.providers.spec import Spec
from stacfs.query.model import Query
from stacfs.results.registry import Results
from stacfs.search.queries import Queries
from stacfs.snapshot import Snapshot
from stacfs.tally import Tally

TIF = "https://data.example/x/B04.tif"
ZIP = (
    "https://download.dataspace.copernicus.eu/odata/v1/"
    "Products(1765043e-0a90-53e1-b0ca-931e3dee10db)/$value"
)
DATA = bytes(range(256)) * 400
QUERYABLES: Doc = {
    "type": "object",
    "properties": {"eo:cloud_cover": {"type": "number"}},
    "links": [{"rel": "self", "href": "https://x/queryables?token=t"}],
}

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
    """A source with two collections that share their items; counts its searches."""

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
        found: dict[str, Doc] = {
            "S2A_1": ITEM,
            "title": ITEM | {"id": "title"},
            ".hidden": {"id": ".hidden"},
        }
        return found.get(iid) if cid in {"a/b", "other"} else None

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        self.searches += 1
        return Page((ITEM, {"id": "title"}, {"id": ".hidden"}))

    def queryables(self, cid: str | None) -> Doc | None:
        return QUERYABLES if cid in {None, "a/b"} else None


class Refusing(Backend):
    """A source whose catalog refuses every search."""

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        return Invalid("no search here")


class Remote:
    """Answers ranges from ``DATA``."""

    def read(self, url: str, window: Window) -> bytes | None:
        assert url.startswith(TIF)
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


def make(
    tmp_path: Path,
    *,
    zips: bool = False,
    remote: Remote | None = None,
    run: Callable[[Callable[[], None]], None] | None = None,
    cache: int = 1 << 20,
) -> Mount:
    """Build a mount with providers ``cdse`` (an API) and ``nbs`` (titled folders)."""
    remote = remote or Remote()
    tally = Tally()
    reader = Reader(
        remote,
        Blocks.sized(cache, tally=tally),
        Spool(tmp_path, size=1 << 20, largest=1 << 20),
        ttl=60.0,
        run=run,
    )
    sources = {
        "cdse": Source(
            Spec("copernicus_dataspace", "https://x/", api=True),
            Backend(),
            "https",
            zips=zips,
        ),
        "nbs": Source(Spec("nbs", "https://y/", titles=True), Backend()),
    }
    log = ErrorLog(providers=sources)
    meta: dict[tuple[str, ...], Callable[[], bytes | Snapshot]] = {
        (LLMS,): lambda: b"# guide\n",
        (META, LOG): log.lines,
        (META, "stats.json"): tally.json,
    }
    results = Results(Search(), ttl=60.0)
    readers = {Reach.PUBLIC: reader}
    return Mount(
        sources,
        Names(),
        readers,
        meta,
        log,
        results,
        Queries(most=3),
    )


def using(mount: Mount, backend: Backend) -> Mount:
    """Replace the backend of provider ``cdse``."""
    spec = mount.sources["cdse"].spec
    return replace(mount, sources=dict(mount.sources) | {"cdse": Source(spec, backend)})


def with_tree(mount: Mount, tree: Lister) -> Mount:
    """Give provider ``cdse`` a product tree."""
    cdse = replace(mount.sources["cdse"], packed=Packed(tree=tree))
    return replace(mount, sources=dict(mount.sources) | {"cdse": cdse})


def searches(mount: Mount) -> int:
    """Count the searches that provider ``cdse`` sent."""
    backend = mount.sources["cdse"].backend
    assert isinstance(backend, Backend)
    return backend.searches


def node(mount: Mount, path: str) -> Node:
    return resolve(mount, parse(path, frozenset(mount.sources)))


def ls(mount: Mount, path: str) -> list[str]:
    found = node(mount, path)
    assert isinstance(found, Folder), found
    return list(found.names())


def cat(mount: Mount, path: str) -> bytes:
    found = node(mount, path)
    assert isinstance(found, Blob), found
    return bytes(found.data)


def logged(log: ErrorLog) -> str:
    """Return the lines of ``log`` as ``path<TAB>message`` lines, oldest first."""
    found = (json.loads(line) for line in bytes(log.lines()).splitlines())
    return "".join(f"{f['path']}\t{f['message']}\n" for f in found)
