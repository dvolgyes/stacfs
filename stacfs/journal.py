"""A bounded, append-only list of lines, read by byte range (§12)."""

import threading
from array import array
from bisect import bisect_right

from stacfs.snapshot import Snapshot

COMPACT = 1024


class Journal:
    """The last lines appended, as one growing file.

    Each byte has a fixed absolute offset. A dropped line is removed from
    memory in batches of up to :data:`COMPACT` lines, so the list is never
    rebuilt for a read.

    :ivar _lines: The lines, oldest first; those before ``_head`` are dropped.
    :ivar _ends: The absolute offset after each line.
    :ivar _base: The absolute offset of the first line in ``_lines``.
    :ivar _head: The index of the oldest kept line.
    :ivar _size: The number of lines kept.
    :ivar _lock: Guards the lines.
    """

    _lines: list[bytes]
    _ends: array[int]
    _base: int
    _head: int
    _size: int
    _lock: threading.Lock

    def __init__(self, size: int) -> None:
        """Create an empty journal.

        Args:
            size: The number of lines kept; the oldest goes first.

        Raises:
            ValueError: When ``size`` is below 1.
        """
        if size < 1:
            raise ValueError(f"a journal keeps at least 1 line, not {size}")
        self._lines = []
        self._ends = array("q")
        self._base = 0
        self._head = 0
        self._size = size
        self._lock = threading.Lock()

    def append(self, line: bytes) -> None:
        """Add ``line`` at the end, and drop the oldest line when full.

        Args:
            line: One line, with its newline.
        """
        with self._lock:
            self._lines.append(line)
            self._ends.append(self._stop() + len(line))
            if len(self._lines) - self._head > self._size:
                self._head += 1
            if self._head >= min(self._size, COMPACT):
                self._base = self._ends[self._head - 1]
                del self._lines[: self._head]
                del self._ends[: self._head]
                self._head = 0

    def snapshot(self) -> Snapshot:
        """Return the kept lines as they are now, without a copy."""
        with self._lock:
            start = self._ends[self._head - 1] if self._head else self._base
            return Snapshot(self._read, start, self._stop())

    def _stop(self) -> int:
        return self._ends[-1] if self._ends else self._base

    def _read(self, start: int, stop: int) -> bytes:
        with self._lock:
            if start < self._base:
                return b""
            first = bisect_right(self._ends, start)
            last = bisect_right(self._ends, stop - 1) + 1
            begin = self._ends[first - 1] if first else self._base
            data = b"".join(self._lines[first:last])
        return data[start - begin : stop - begin]
