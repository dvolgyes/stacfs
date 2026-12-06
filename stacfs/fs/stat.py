"""The attributes of a node (§10, §11)."""

from stat import S_IFDIR, S_IFLNK, S_IFREG

from stacfs.data.blocks import BLOCK
from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Folder
from stacfs.nodes.link import Link
from stacfs.nodes.node import Node
from stacfs.nodes.payload import Payload
from stacfs.nodes.zipped import Zipped


def stat(node: Node, ino: int, owner: tuple[int, int], mtime: int) -> dict[str, int]:
    """Return the ``stat`` fields of ``node``.

    Args:
        node: The node.
        ino: Its inode number.
        owner: The user and group IDs of the mount.
        mtime: The modification time in nanoseconds.

    Returns:
        The fields that ``getattr`` returns.
    """
    match node:
        case Folder(writable=writable):
            mode, size, links = S_IFDIR | (0o755 if writable else 0o555), 0, 2
        case Blob(data=data, writable=writable):
            mode, size, links = S_IFREG | (0o644 if writable else 0o444), len(data), 1
        case Payload(size=found):
            mode, size, links = S_IFREG | 0o444, found, 1
        case Zipped(member=member):
            mode, size, links = S_IFREG | 0o444, member.size, 1
        case Link(target=target):
            mode, size, links = S_IFLNK | 0o777, len(target.encode()), 1
    return {
        "st_mode": mode,
        "st_ino": ino,
        "st_nlink": links,
        "st_size": size,
        "st_blocks": (size + 511) // 512,
        "st_blksize": BLOCK,
        "st_uid": owner[0],
        "st_gid": owner[1],
        "st_atime": mtime,
        "st_mtime": mtime,
        "st_ctime": mtime,
    }
