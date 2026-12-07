"""The tiles of a tiled TIFF, from the head of the file (§8.4)."""

from bisect import bisect_right
from dataclasses import dataclass

from stacfs.invalid import Invalid
from stacfs.net.window import Window
from stacfs.vrt.tiff import directory

OFFSETS, COUNTS = 324, 325
TAGS = frozenset({OFFSETS, COUNTS})
DIRECTORIES = 64
LARGEST = 8 << 20


@dataclass(frozen=True)
class Tiles:
    """The byte ranges of the tiles of all image directories, in file order.

    :ivar starts: The first byte of each tile, ascending.
    :ivar stops: The byte after each tile.
    """

    starts: tuple[int, ...] = ()
    stops: tuple[int, ...] = ()

    @classmethod
    def parse(cls, head: bytes) -> "Tiles":
        """Return the tiles whose tables lie in ``head``.

        The chain of image directories is followed up to
        :data:`DIRECTORIES`; it stops at the first directory or tile table
        that is not inside ``head``. Bytes that are no tiled TIFF give no
        tiles; empty tiles are left out.

        Args:
            head: The first bytes of the file.

        Returns:
            The tiles.
        """
        spans: set[tuple[int, int]] = set()
        for index in range(DIRECTORIES):
            found = directory(head, tags=TAGS, index=index)
            if isinstance(found, Invalid):
                break
            offsets, counts = found.get(OFFSETS, ()), found.get(COUNTS, ())
            if isinstance(offsets, tuple) and isinstance(counts, tuple):
                spans.update(
                    (start, start + size)
                    for start, size in zip(offsets, counts, strict=False)
                    if size > 0
                )
        ordered = sorted(spans)
        return cls(tuple(a for a, _ in ordered), tuple(b for _, b in ordered))

    def around(self, window: Window, total: int) -> tuple[Window, range] | None:
        """Return the tiles that hold the first and the last byte of ``window``.

        Args:
            window: The bytes read.
            total: The object size, which cuts the last tile.

        Returns:
            The bytes from the start of the first tile to the end of the
            last, and the tile numbers in file order; ``None`` when a byte
            lies in no tile or the tiles span more than :data:`LARGEST` bytes.
        """
        first, last = self._find(window.start), self._find(window.stop - 1)
        if first is None or last is None:
            return None
        cover = Window(self.starts[first], min(self.stops[last], total))
        if cover.stop - cover.start > LARGEST:
            return None
        return cover, range(first, last + 1)

    def _find(self, at: int) -> int | None:
        index = bisect_right(self.starts, at) - 1
        return index if index >= 0 and at < self.stops[index] else None
