"""A download sink that stores prefetched blocks as they complete (§8.4)."""

from stacfs.data.blocks import BLOCK, Blocks, Key
from stacfs.data.ledger import Ledger

TAIL = 1 << 20


class Filler:
    """Stores each claimed block of a streamed window as soon as it is complete.

    When no file handle reads the URL any more, it stops at the next block
    border, unless at most :data:`TAIL` bytes are left; the rest of the
    reply is then not read.

    :ivar _blocks: The block cache.
    :ivar _ledger: The prefetch budget and the open files.
    :ivar _url: The object URL.
    :ivar _claimed: The claimed blocks not stored yet.
    :ivar _index: The block that ``_buf`` fills.
    :ivar _buf: The bytes of block ``_index`` so far.
    :ivar _left: The bytes of the window not received yet.
    """

    _blocks: Blocks
    _ledger: Ledger
    _url: str
    _claimed: set[int]
    _index: int
    _buf: bytearray
    _left: int

    def __init__(
        self, blocks: Blocks, ledger: Ledger, url: str, claimed: list[int], stop: int
    ) -> None:
        """Create a sink for the window from the first claimed block to ``stop``.

        Args:
            blocks: The block cache.
            ledger: The prefetch budget and the open files.
            url: The object URL.
            claimed: The claimed blocks, in order.
            stop: The end of the window, in bytes.
        """
        self._blocks = blocks
        self._ledger = ledger
        self._url = url
        self._claimed = set(claimed)
        self._index = claimed[0]
        self._buf = bytearray()
        self._left = stop - claimed[0] * BLOCK

    def __call__(self, chunk: bytes) -> int:
        """Take the bytes of ``chunk`` up to a stop; return how many were taken."""
        taken = 0
        while taken < len(chunk):
            if not self._buf and self._left > TAIL and not self._ledger.open(self._url):
                break
            part = chunk[taken : taken + BLOCK - len(self._buf)]
            self._buf += part
            taken += len(part)
            self._left -= len(part)
            if len(self._buf) == BLOCK or not self._left:
                self._store()
        return taken

    def unclaimed(self) -> list[Key]:
        """Return the claimed blocks that were not stored."""
        return [(self._url, i) for i in sorted(self._claimed)]

    def _store(self) -> None:
        key = (self._url, self._index)
        if self._index in self._claimed:
            self._ledger.stored(key)
            self._blocks.memo.put(key, bytes(self._buf))
            self._blocks.flights.release([key])
            self._claimed.discard(self._index)
        self._index += 1
        self._buf = bytearray()
