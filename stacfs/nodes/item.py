"""Item directories: ``{p}/{coll}/{id}/`` (§3, §4.2, §7, §8.1)."""

from collections.abc import Callable, Mapping
from errno import ENOENT
from functools import cache

from stacfs.assets.table import Table
from stacfs.assets.tabulate import tabulate
from stacfs.backends.doc import Doc
from stacfs.errors import StacError
from stacfs.nodes.asset import asset
from stacfs.nodes.blob import Blob
from stacfs.nodes.fetched import fetched
from stacfs.nodes.folder import Child, Folder
from stacfs.nodes.member import member
from stacfs.nodes.mount import Mount
from stacfs.nodes.nested import nested
from stacfs.nodes.node import Node
from stacfs.nodes.product import NAME, product
from stacfs.nodes.ready import ready
from stacfs.nodes.source import Source
from stacfs.nodes.unpacked import unpacked
from stacfs.nodes.vrt import vrt
from stacfs.nodes.zipdir import zipdir
from stacfs.project.levels import LEVELS
from stacfs.vrt.filled import filled

LEVEL = LEVELS["item"]


def item(
    mount: Mount,
    source: Source,
    where: tuple[str, str],
    doc: Doc,
    rest: tuple[str, ...],
) -> Node:
    """Return the item directory, or the node at ``rest`` below it.

    Args:
        mount: The mount state.
        source: The provider of the item.
        where: The provider and collection directory names.
        doc: The item.
        rest: The names below the item directory.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a name that does not exist.
    """
    uuid = unpacked(source, doc)
    table = tabulate(
        doc.get("assets"),
        (*source.rules, *source.spec.rules),
        where,
        zips=source.zips,
        packed=NAME if uuid else None,
        unzip=source.packed.unzip is not None,
    )
    meta = source.projections.files(
        doc, LEVEL, mount.names, taken=frozenset((*table.files, *table.folders))
    )
    path = "/".join((*where, mount.names.name(str(doc.get("id", "")))))
    if not rest:
        for note in table.clashes:
            mount.log.add(path, note)
        listed = cache(lambda: _entries(mount, source, doc, table, meta))
        return Folder(
            lambda: list(listed()),
            known=lambda: {n: c for n, c in listed().items() if c is not None},
        )
    head = rest[0]
    below: dict[str, Callable[[], Node]] = {
        "properties": lambda: nested(mount, doc.get(head), rest[1:]),
        "assets": lambda: _asset(mount, source, doc, table.keys, rest[1:]),
    }
    if uuid:
        below[NAME] = lambda: product(mount, source, uuid, rest[1:], f"/{path}/{NAME}")
    if table.keys:
        below["vrt"] = lambda: vrt(
            mount,
            source,
            filled(doc, table.keys, source.spec.bands, where),
            rest[1:],
            f"/{path}",
        )
    if head in below:
        return below[head]()
    if head in table.folders:
        key = table.folders[head]
        return zipdir(
            mount, source, member(doc, key), rest, (path, mount.names.name(key))
        )
    if head in table.files and len(rest) == 1:
        found = fetched(
            mount,
            source,
            member(doc, table.files[head]),
            siblings=(member(doc, k) for k in table.files.values()),
        )
        if found is not None:
            return found
    if head in meta and len(rest) == 1:
        return Blob(meta[head])
    raise StacError(ENOENT, "")


def _entries(
    mount: Mount, source: Source, doc: Doc, table: Table, meta: Mapping[str, bytes]
) -> dict[str, Child | None]:
    """Return each entry name with its node, or ``None`` when only a request can tell."""
    first: dict[str, Child | None] = {"item.json": Blob(meta["item.json"])}
    first |= {
        k: Folder(tuple)
        for k in ("properties", "assets")
        if isinstance(doc.get(k), dict)
    }
    if table.keys:
        first["vrt"] = Folder(tuple)
    first |= dict.fromkeys(table.folders, Folder(tuple))
    data = {n: ready(mount, source, member(doc, k)) for n, k in table.files.items()}
    return first | data | {n: Blob(d) for n, d in meta.items() if n not in first}


def _asset(
    mount: Mount, source: Source, doc: Doc, keys: tuple[str, ...], rest: tuple[str, ...]
) -> Node:
    if not rest:
        return Folder(
            lambda: [mount.names.name(k) for k in keys],
            known=lambda: {mount.names.name(k): Folder(tuple) for k in keys},
        )
    key = mount.names.decode(rest[0])
    if key is None or key not in keys:
        raise StacError(ENOENT, "")
    others = (member(doc, k) for k in keys)
    return asset(mount, source, member(doc, key), rest[1:], siblings=others)
