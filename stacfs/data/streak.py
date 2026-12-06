"""Runs of reads that start in consecutive blocks, for read-ahead (§8.4)."""

from dataclasses import dataclass, replace

GAP = 10.0


@dataclass(frozen=True)
class Streak:
    """The consecutive blocks in which the reads of one file handle started.

    :ivar block: The start block of the last counted read.
    :ivar count: The consecutive blocks so far, ``block`` included.
    :ivar at: When the read of ``block`` was counted, in monotonic seconds.
    :ivar edge: The first block after the blocks that this streak prefetched.
    """

    block: int
    count: int
    at: float
    edge: int = 0

    def step(self, block: int, now: float) -> "Streak":
        """Return the streak after a read that starts in ``block`` at ``now``.

        A read that starts in the same block neither counts nor resets. A
        read that starts in the next block at most :data:`GAP` seconds after
        the last counted one counts. Any other read starts a new streak.
        """
        if block == self.block:
            return self
        if block == self.block + 1 and now - self.at <= GAP:
            return replace(self, block=block, count=self.count + 1, at=now)
        return Streak(block, 1, now)
