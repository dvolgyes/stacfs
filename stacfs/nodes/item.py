"""Item directories: ``{p}/{coll}/{id}/`` (§3, §4.2, §7, §8.1)."""

from collections.abc import Mapping
from errno import ENOENT

from stacfs.assets.tabulate import tabulate
from stacfs.backends.doc import Doc
from stacfs.errors import StacError
from stacfs.nodes.asset import asset
from stacfs.nodes.blob import Blob
from stacfs.nodes.fetched import fetched
from stacfs.nodes.folder import Folder
from stacfs.nodes.member import member
from stacfs.nodes.mount import Mount
from stacfs.nodes.nested import nested
from stacfs.nodes.node import Node
from stacfs.nodes.source import Source
from stacfs.project.files import files
from stacfs.project.levels import LEVELS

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
    table = tabulate(doc.get("assets"), source.spec.rules, where, zips=source.zips)
    meta = files(doc, LEVEL, mount.names, taken=frozenset(table.files))
    if not rest:
        path = "/".join((*where, mount.names.name(str(doc.get("id", "")))))
        for note in table.clashes:
            mount.log.add(path, note)
        return Folder(lambda: _entries(doc, table.files, meta))
    head = rest[0]
    if head == "properties":
        return nested(mount, doc.get(head), rest[1:])
    if head == "assets":
        return _asset(mount, source, doc, table.keys, rest[1:])
    if head in table.files and len(rest) == 1:
        found = fetched(mount, source, member(doc, table.files[head]))
        if found is not None:
            return found
    if head in meta and len(rest) == 1:
        return Blob(meta[head])
    raise StacError(ENOENT, "")


def _entries(doc: Doc, data: Mapping[str, str], meta: Mapping[str, bytes]) -> list[str]:
    first = ["item.json"]
    first += [k for k in ("properties", "assets") if isinstance(doc.get(k), dict)]
    return [*first, *data, *(n for n in meta if n != "item.json")]


def _asset(
    mount: Mount, source: Source, doc: Doc, keys: tuple[str, ...], rest: tuple[str, ...]
) -> Node:
    if not rest:
        return Folder(lambda: [mount.names.name(k) for k in keys])
    key = mount.names.decode(rest[0])
    if key is None or key not in keys:
        raise StacError(ENOENT, "")
    return asset(mount, source, member(doc, key), rest[1:])
