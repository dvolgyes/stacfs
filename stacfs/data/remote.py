"""The remote reads that asset data needs (§9)."""

from typing import Protocol

from stacfs.net.measure import Measure
from stacfs.net.sink import Sink
from stacfs.net.window import Window


class Remote(Protocol):
    """Ranged reads, sizes, and whole downloads of remote objects."""

    def read(self, url: str, window: Window) -> bytes | None:
        """Return the bytes of ``window``, or ``None`` when the server ignores ranges."""
        ...

    def size(self, url: str) -> Measure:
        """Return the object size, ``None`` when no reply states it, and range support."""
        ...

    def download(
        self,
        url: str,
        sink: Sink,
        limit: int,
        *,
        window: Window | None = None,
        background: bool = False,
    ) -> int:
        """Write the object, or the bytes of ``window``, to ``sink``; return the bytes it took."""
        ...
