"""The size of a remote object and its range support (§8.3)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Measure:
    """What a size request found out about an object.

    :ivar size: The size in bytes; ``None`` when no reply states it.
    :ivar ranged: ``False`` when range requests fail while a plain GET works,
        so reads must go through the spool.
    """

    size: int | None
    ranged: bool = True
