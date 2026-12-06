"""The block cache (§8.4, §13)."""

from dataclasses import dataclass, field

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.data.flights import Flights

BLOCK = 256 * 1024

type Key = tuple[str, int]


@dataclass(frozen=True)
class Blocks:
    """Blocks of ``BLOCK`` bytes per URL, least recently used first out.

    :ivar memo: ``(url, index)`` to the block bytes.
    :ivar size: The most bytes that ``memo`` keeps.
    :ivar flights: The blocks being fetched.
    """

    memo: Memo[Key, bytes]
    size: int
    flights: Flights[Key] = field(default_factory=Flights)

    @classmethod
    def sized(cls, size: int) -> "Blocks":
        """Return an empty cache that keeps at most ``size`` bytes."""
        return cls(Memo(Bound(weight=size), weigh=len), size)
