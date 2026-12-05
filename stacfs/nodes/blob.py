"""A file node with bytes in memory."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Blob:
    """A small file produced from catalog data.

    :ivar data: The file content.
    :ivar writable: Whether it is the ``filter.json`` of a written-form query
        directory (§6.3).
    """

    data: bytes
    writable: bool = False
