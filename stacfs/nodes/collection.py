"""Collection directories: ``{p}/{coll}/`` (§3, §4.2, §4.3, §7)."""

from collections.abc import Mapping
from errno import ENOENT

from stacfs.backends.doc import Doc
from stacfs.errors import StacError
from stacfs.nodes.asset import asset
from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Child, Folder
from stacfs.nodes.item import item
from stacfs.nodes.itemnames import itemnames
from stacfs.nodes.link import Link
from stacfs.nodes.listing import listing
from stacfs.nodes.mount import Mount
from stacfs.nodes.nested import nested
from stacfs.nodes.node import Node
from stacfs.nodes.pages import pages
from stacfs.nodes.queryables import NAME, queryables
from stacfs.nodes.source import Source
from stacfs.paths.page_name import page_name
from stacfs.paths.reserved import NEXT, PAGES
from stacfs.project.levels import LEVELS

LEVEL = LEVELS["collection"]


def collection(
    mount: Mount,
    source: Source,
    where: tuple[str, str],
    cid: str,
    rest: tuple[str, ...],
) -> Node:
    """Return the collection directory, or the node at ``rest`` below it.

    A name that is a fixed or projected entry wins over an item ID (§4.2).

    Args:
        mount: The mount state.
        source: The provider of the collection.
        where: The provider and collection directory names.
        cid: The collection ID.
        rest: The names below the collection directory.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a name that does not exist.
    """
    doc = source.backend.collection(cid)
    if doc is None:
        raise StacError(ENOENT, "")
    meta = source.projections.files(doc, LEVEL, mount.names)
    if not rest:
        return Folder(
            lambda: [
                *_entries(mount, source, cid, doc, meta),
                *([NAME] if source.backend.capabilities().filter else []),
            ],
            writable=True,
            known=lambda: _entries(mount, source, cid, doc, meta),
        )
    head = rest[0]
    below = {
        "summaries": lambda: nested(mount, doc.get(head), rest[1:]),
        "assets": lambda: _asset(mount, source, doc, rest[1:]),
        NAME: lambda: queryables(source, cid, rest[1:]),
    }
    if head in below:
        return below[head]()
    if head in {NEXT, PAGES}:
        walk = listing(mount, source, cid)
        return pages(mount, walk, rest, where=("/" + "/".join(rest), ""))
    if head in LEVEL.fixed or head in meta:
        if head in meta and len(rest) == 1:
            return Blob(meta[head])
        raise StacError(ENOENT, "")
    iid = mount.names.decode(head)
    found = source.backend.item(cid, iid) if iid else None
    if found is None:
        raise StacError(ENOENT, "")
    return item(mount, source, where, found, rest[1:])


def _entries(
    mount: Mount, source: Source, cid: str, doc: Doc, meta: Mapping[str, bytes]
) -> dict[str, Child]:
    first: dict[str, Child] = {"collection.json": Blob(meta["collection.json"])}
    first |= {
        k: Folder(tuple)
        for k in ("summaries", "assets")
        if isinstance(doc.get(k), dict)
    }
    shown = first | {n: Blob(d) for n, d in meta.items() if n not in first}
    taken = LEVEL.fixed | set(shown)
    page = listing(mount, source, cid).page(1)
    ids = itemnames(mount.names, page) if page is not None else []
    more = (
        {NEXT: Link(f"{PAGES}/{page_name(2)}")}
        if page is not None and page.cursor is not None
        else {}
    )
    return (
        shown
        | {i: Folder(tuple) for i in ids if i not in taken}
        | more
        | {PAGES: Folder(tuple)}
    )


def _asset(mount: Mount, source: Source, doc: Doc, rest: tuple[str, ...]) -> Node:
    assets = doc.get("assets")
    if not isinstance(assets, Mapping):
        raise StacError(ENOENT, "")
    if not rest:
        return Folder(
            lambda: [mount.names.name(str(k)) for k in assets],
            known=lambda: {
                mount.names.name(str(k)): Folder(tuple)
                for k, v in assets.items()
                if isinstance(v, Mapping)
            },
        )
    key = mount.names.decode(rest[0])
    found = assets.get(key) if key else None
    if not isinstance(found, Mapping):
        raise StacError(ENOENT, "")
    return asset(mount, source, found, rest[1:])
