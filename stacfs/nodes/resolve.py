"""The node of a parsed path (§4.1)."""

from dataclasses import replace
from errno import ENOENT

from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.filtered import filtered
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.provider import provider
from stacfs.paths.location import Location
from stacfs.paths.reserved import LLMS, META


def resolve(mount: Mount, location: Location) -> Node:
    """Return what ``location`` names.

    A directory that can hold query directories also lists the written-form
    query directories registered in it (§6.2). A name that does not exist
    gives ``StacError`` with ``ENOENT``; a failing source gives its error.

    Args:
        mount: The mount state.
        location: The parsed path.

    Returns:
        The node.
    """
    found = _node(mount, location)
    if not (isinstance(found, Folder) and found.writable):
        return found
    listed = found.names
    return replace(
        found, names=lambda: [*listed(), *mount.queries.children(location.raw)]
    )


def _node(mount: Mount, location: Location) -> Node:
    if location.kind != "object":
        return filtered(mount, location)
    parts = location.parts
    if not parts:
        return Folder(
            lambda: [META, LLMS, *mount.sources],
            writable=True,
            known=lambda: {
                META: Folder(tuple),
                LLMS: Blob(mount.meta[LLMS,]()),
                **{n: Folder(tuple, writable=True) for n in mount.sources},
            },
        )
    if parts[0] in mount.sources:
        return provider(mount, parts[0], parts[1:])
    if parts == (META,):
        return Folder(lambda: [p[1] for p in mount.meta if p[0] == META])
    if parts not in mount.meta:
        raise StacError(ENOENT, "")
    return Blob(mount.meta[parts]())
