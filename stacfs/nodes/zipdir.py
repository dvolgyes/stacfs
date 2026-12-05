"""The ``product.zip/`` directory of a zip asset (§8.7, D34)."""

from collections.abc import Callable, Mapping
from errno import ENOENT
from functools import partial

from stacfs.assets.mime import extension
from stacfs.errors import StacError
from stacfs.nodes.fetched import fetched
from stacfs.nodes.folder import Child, Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.payload import Payload
from stacfs.nodes.source import Source
from stacfs.nodes.zipped import Zipped
from stacfs.nodes.ziptree import ziptree
from stacfs.zips.layout import Layout
from stacfs.zips.unzip import Unzip

type Load = Callable[[], tuple[Payload, Layout]]


def zipdir(
    mount: Mount,
    source: Source,
    asset: Mapping[str, object],
    rest: tuple[str, ...],
    where: tuple[str, str],
) -> Node:
    """Return the zip directory ``rest[0]`` of an item, or a node below it.

    The zip directory itself needs no request until it is listed; any name
    below it loads the member tree, which the provider's ``Unzip`` caches.
    Entries are listed in zip order.

    Args:
        mount: The mount state.
        source: The provider of the item.
        asset: The zip asset.
        rest: The zip directory name, then the names below it.
        where: The item directory path and the encoded asset key.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a name that is not listed, or when the
            provider shows no zip directories.
    """
    unzip = source.packed.unzip
    if unzip is None:
        raise StacError(ENOENT, "")
    data = f"data.{extension(asset.get('href'), asset.get('type'))}"
    origin = f"/{where[0]}/assets/{where[1]}/{data}"
    load = partial(ziptree, unzip, partial(fetched, mount, source, asset), origin)
    below = rest[1:]
    if below:
        found = _children(unzip, load, below[:-1], origin).get(below[-1])
        if found is None:
            raise StacError(ENOENT, "")
        if isinstance(found, Zipped):
            return found
    return Folder(
        partial(_listed, mount, load, below, f"/{where[0]}/{rest[0]}"),
        known=partial(_children, unzip, load, below, origin),
    )


def _listed(mount: Mount, load: Load, rest: tuple[str, ...], where: str) -> list[str]:
    _, layout = load()
    if not rest and layout.hidden:
        mount.log.add(
            where,
            f"{layout.hidden} zip members are not listed: their names are not "
            "plain, or their paths are taken",
        )
    return list(layout.dirs.get(rest, ()))


def _children(
    unzip: Unzip, load: Load, rest: tuple[str, ...], origin: str
) -> dict[str, Child]:
    found, layout = load()
    children: dict[str, Child] = {}
    for name in layout.dirs.get(rest, ()):
        path = (*rest, name)
        member = layout.files.get(path)
        label = f"zip member {'/'.join(path)} of {origin}"
        children[name] = (
            Folder(tuple)
            if member is None
            else Zipped(found.url, found.size, member, label, unzip)
        )
    return children
