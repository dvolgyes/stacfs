"""The limits of an in-memory cache (§13)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Bound:
    """How long and how much a cache keeps.

    :ivar ttl: Seconds an entry stays valid; ``None`` keeps it until evicted.
    :ivar items: Most entries kept; the least recently used goes first.
    :ivar weight: Most total weight kept, as measured by the cache.
    :ivar sliding: Whether each access restarts the entry's time.
    """

    ttl: float | None = None
    items: int | None = None
    weight: int | None = None
    sliding: bool = False
