"""One entry of a product tree listing (§8.7)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    """A file or directory of a product tree.

    :ivar name: The node name; a plain name that needs no encoding.
    :ivar folder: Whether the node has children.
    :ivar size: The file size in bytes; 0 for a directory.
    """

    name: str
    folder: bool
    size: int
