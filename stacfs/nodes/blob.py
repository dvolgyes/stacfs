"""A file node with bytes in memory."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Blob:
    """A small file produced from catalog data.

    :ivar data: The file content.
    """

    data: bytes
