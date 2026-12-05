"""The node of a parsed path (§4.1)."""

from errno import ENOENT

from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.filtered import filtered
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.provider import provider
from stacfs.paths.location import Location
from stacfs.paths.reserved import META


def resolve(mount: Mount, location: Location) -> Node:
    """Return what ``location`` names.

    Args:
        mount: The mount state.
        location: The parsed path.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a name that does not exist; the backend's
            error when a source fails.
    """
    if location.kind != "object":
        return filtered(mount, location)
    parts = location.parts
    if not parts:
        return Folder(lambda: [META, *mount.sources], writable=True)
    if parts[0] != META:
        return provider(mount, parts[0], parts[1:])
    if len(parts) == 1:
        return Folder(lambda: list(mount.meta))
    if len(parts) > 2 or parts[1] not in mount.meta:
        raise StacError(ENOENT, "")
    return Blob(mount.meta[parts[1]]())
