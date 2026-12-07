"""A file node with bytes in memory."""

from collections.abc import Callable
from dataclasses import dataclass, field

from stacfs.snapshot import Snapshot


@dataclass(frozen=True)
class Blob:
    """A small file produced from catalog data.

    :ivar data: The file content; a snapshot for a growing log.
    :ivar writable: Whether it is the ``filter.json`` of a written-form query
        directory (§6.3).
    :ivar check: Runs at open; a returned reason refuses the open (§8.5).
    """

    data: bytes | Snapshot
    writable: bool = False
    check: Callable[[], str | None] | None = field(default=None, compare=False)
