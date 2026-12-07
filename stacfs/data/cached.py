"""Reads through the block cache: coalesced and single-flight fetches (§8.4)."""

from collections.abc import Callable, Iterator
from errno import EIO

from stacfs.data.blocks import BLOCK, Blocks
from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.window import Window

type Fetch = Callable[[Window], bytes | None]


def cached(
    blocks: Blocks, url: str, window: Window, total: int, fetch: Fetch
) -> bytes | None:
    """Return the bytes of ``window``, or ``None`` when ``fetch`` gives ``None``.

    Each run of missing blocks is fetched with one request. A block that
    another read is fetching is waited for, not fetched again.

    Args:
        blocks: The block cache.
        url: The object URL, the cache key.
        window: The bytes to read; ``window.stop`` is at most ``total``.
        total: The object size, which bounds the last block.
        fetch: Reads a window of the object.

    Returns:
        The bytes, or ``None`` when the object must be spooled.
    """
    span = range(window.start // BLOCK, (window.stop - 1) // BLOCK + 1)
    got: dict[int, bytes] = {}
    while len(got) < len(span):
        for i in span:
            found = None if i in got else blocks.memo.find((url, i))
            if found is not None:
                got[i] = found[0]
                blocks.tally.blocks("hits")
        mine, theirs = blocks.flights.claim((url, i) for i in span if i not in got)
        try:
            fetched = _fetch(blocks, url, [i for _, i in mine], total, fetch)
        finally:
            blocks.flights.release(mine)
        if fetched is None:
            return None
        got.update(fetched)
        for event in theirs:
            event.wait()
    skip = window.start - span.start * BLOCK
    return b"".join(got[i] for i in span)[skip : skip + window.stop - window.start]


def _fetch(
    blocks: Blocks, url: str, indices: list[int], total: int, fetch: Fetch
) -> dict[int, bytes] | None:
    got: dict[int, bytes] = {}
    for run in _runs(indices):
        start, stop = run.start * BLOCK, min(run.stop * BLOCK, total)
        data = fetch(Window(start, stop))
        if data is None:
            return None
        if len(data) != stop - start:
            raise StacError(EIO, f"{bare(url)}: the object is shorter than its size")
        for i in run:
            got[i] = data[(i - run.start) * BLOCK : (i - run.start + 1) * BLOCK]
            blocks.memo.put((url, i), got[i])
        blocks.tally.blocks("fetched", amount=len(run))
    return got


def _runs(indices: list[int]) -> Iterator[range]:
    start = 0
    for pos in range(1, len(indices) + 1):
        if pos == len(indices) or indices[pos] != indices[pos - 1] + 1:
            yield range(indices[start], indices[pos - 1] + 1)
            start = pos
