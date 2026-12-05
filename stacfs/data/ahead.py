"""Read-ahead for sequential reads of one object (§8.4)."""

from dataclasses import dataclass

from stacfs.net.window import Window

AHEAD = 8 << 20


@dataclass(frozen=True)
class Stream:
    """The window last fetched for one object.

    :ivar window: The fetched bytes.
    :ivar steps: Sequential reads that led to it; ``0`` after a jump.
    """

    window: Window
    steps: int = 0

    def follow(self, window: Window, total: int) -> tuple[Window, "Stream"]:
        """Return the bytes to fetch for a read of ``window``, and the next stream.

        A read inside this window, or at most one read length before it,
        fetches itself and keeps the stream. A read that starts in this
        window or right after it is sequential: from the third such read in
        a row on, the fetch is 4, 8, 16, ... read lengths long, at most
        :data:`AHEAD` bytes, so that a copy over a slow link needs few
        requests. Any other read starts over and fetches only itself, so
        scattered reads, such as COG tiles, fetch no bytes they do not need.

        Args:
            window: The bytes the caller reads; ``window.stop`` is at most ``total``.
            total: The object size.

        Returns:
            The window to fetch, which starts at ``window.start`` and holds
            it, and the next stream.
        """
        size, seen = window.stop - window.start, self.window
        if seen.start - size <= window.start and window.stop <= seen.stop:
            return window, self
        if not seen.start <= window.start <= seen.stop + size:
            return window, Stream(window)
        steps = self.steps + 1
        reach = max(size, min(AHEAD, size << steps)) if steps >= 2 else size
        fetch = Window(window.start, min(total, window.start + reach))
        return fetch, Stream(fetch, steps)
