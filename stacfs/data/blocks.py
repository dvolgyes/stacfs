"""The block cache (§8.4, §13)."""

from dataclasses import dataclass, field

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.data.flights import Flights
from stacfs.tally import Tally

BLOCK = 256 * 1024

type Key = tuple[str, int]


@dataclass(frozen=True)
class Blocks:
    """Blocks of ``BLOCK`` bytes per URL, least recently used first out.

    :ivar memo: ``(url, index)`` to the block bytes.
    :ivar size: The most bytes that ``memo`` keeps.
    :ivar flights: The blocks being fetched.
    :ivar tally: Counts the hits, the fetched blocks, and the prefetched blocks.
    """

    memo: Memo[Key, bytes]
    size: int
    flights: Flights[Key] = field(default_factory=Flights)
    tally: Tally = field(default_factory=Tally)

    @classmethod
    def sized(cls, size: int, *, tally: Tally | None = None) -> "Blocks":
        """Return an empty cache that keeps at most ``size`` bytes.

        Args:
            size: The most bytes kept.
            tally: Counts the use of the cache; ``None`` counts into a
                tally of its own.

        Returns:
            The cache.
        """
        return cls(Memo(Bound(weight=size), weigh=len), size, tally=tally or Tally())
