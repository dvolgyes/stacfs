"""The ``Product/`` tree of a Copernicus Data Space item (§8.7, D32)."""

from errno import EIO, ENOENT

from stacfs.errors import StacError
from stacfs.nodes.folder import Child, Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.payload import Payload
from stacfs.nodes.source import Source
from stacfs.products.listing import Listing
from stacfs.products.url import url

NAME = "Product"


def product(
    mount: Mount, source: Source, uuid: str, rest: tuple[str, ...], path: str
) -> Node:
    """Return the tree directory ``rest`` of product ``uuid``, or a file in it.

    Each directory on the way is resolved from the cached listing of its
    parent, so request URLs hold only listed names. A directory is listed
    on first use; a file reads ``…/$value`` with its listed size.

    Args:
        mount: The mount state.
        source: The provider; its ``tree`` loads the listings.
        uuid: The checked product UUID.
        rest: The names below ``Product/``.
        path: The mount path of ``Product/``.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a name that is not listed; ``EIO`` when a
            listing cannot be loaded.
    """
    for depth, name in enumerate(rest):
        found = {
            e.name: e for e in _listing(mount, source, uuid, rest[:depth], path).entries
        }
        entry = found.get(name)
        if entry is None or (not entry.folder and depth < len(rest) - 1):
            raise StacError(ENOENT, "")
        if not entry.folder:
            return Payload(url(uuid, rest, "$value"), entry.size)
    return Folder(
        lambda: [
            e.name for e in _listing(mount, source, uuid, rest, path, note=True).entries
        ],
        known=lambda: {
            e.name: _child(uuid, (*rest, e.name), e.folder, e.size)
            for e in _listing(mount, source, uuid, rest, path).entries
        },
    )


def _listing(
    mount: Mount,
    source: Source,
    uuid: str,
    names: tuple[str, ...],
    path: str,
    *,
    note: bool = False,
) -> Listing:
    where = "/".join((path, *names))
    if source.packed.tree is None:
        raise StacError(ENOENT, "")
    try:
        found = source.packed.tree(uuid, names)
    except StacError as error:
        hint = (
            "the zip is readable as assets/Product/data.zip"
            if source.zips
            else "--cdse-zip makes the zip readable as assets/Product/data.zip"
        )
        mount.log.add(where, f"{error.message}; {hint}")
        raise StacError(EIO, error.message) from None
    if note and found.hidden:
        mount.log.add(
            where, f"{found.hidden} entries are not listed: their names are not plain"
        )
    return found


def _child(uuid: str, names: tuple[str, ...], folder: bool, size: int) -> Child:
    return Folder(tuple) if folder else Payload(url(uuid, names, "$value"), size)
