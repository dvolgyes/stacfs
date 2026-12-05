"""The node and inode of a mount path."""

from stacfs.fs.ino import ino
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.resolve import resolve
from stacfs.paths.parse import parse


def lookup(mount: Mount, path: str) -> tuple[Node, int]:
    """Return the node that ``path`` names and its inode number.

    Args:
        mount: The mount state.
        path: An absolute path inside the mount.

    Returns:
        The node and its inode number.
    """
    location = parse(path, frozenset(mount.sources))
    return resolve(mount, location), ino("/" + "/".join(location.raw))
