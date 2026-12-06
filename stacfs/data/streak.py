"""Runs of reads that cover consecutive blocks, for read-ahead (§8.4)."""

from dataclasses import dataclass, replace

GAP = 10.0


@dataclass(frozen=True)
class Streak:
    """The consecutive blocks that the reads of one file handle covered.

    :ivar block: The block in which the last counted read ended.
    :ivar count: The consecutive blocks covered so far, ``block`` included.
    :ivar reads: The counted reads.
    :ivar at: When the last read was counted, in monotonic seconds.
    :ivar edge: The first block after the blocks that this streak prefetched.
    """

    block: int
    count: int
    reads: int
    at: float
    edge: int = 0

    @classmethod
    def start(cls, first: int, last: int, now: float) -> "Streak":
        """Return a new streak of one read that covers blocks ``first`` to ``last``."""
        return cls(last, last - first + 1, 1, now)

    def step(self, first: int, last: int, now: float) -> "Streak":
        """Return the streak after a read of blocks ``first`` to ``last`` at ``now``.

        A read that starts in the block where the last counted read ended,
        or in the next block, at most :data:`GAP` seconds after it, counts
        the blocks that it adds. A read inside ``block`` neither counts nor
        resets. Any other read starts a new streak.
        """
        if first == last == self.block:
            return self
        if first in {self.block, self.block + 1} and now - self.at <= GAP:
            return replace(
                self,
                block=last,
                count=self.count + last - self.block,
                reads=self.reads + 1,
                at=now,
            )
        return Streak.start(first, last, now)
