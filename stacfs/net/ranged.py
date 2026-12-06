"""The checks of a reply to a Range request (§8.2, D22)."""

from collections.abc import Callable, Iterable
from errno import EIO

import httpx2

from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.body import body
from stacfs.net.content_range import ContentRange
from stacfs.net.fail import fail
from stacfs.net.sized import sized
from stacfs.net.window import Window


def ranged(
    resp: httpx2.Response,
    url: str,
    window: Window,
    *,
    spill: Callable[[Iterable[bytes], int | None], None] | None = None,
) -> bytes | None:
    """Return the bytes of ``window`` from a reply, or ``None`` when the object must be spooled.

    A 200 means the server ignores Range; its body, the whole object, goes
    to ``spill`` with its declared length. A 416 without ``bytes */size``
    means it refuses ranges for this object; with it, the read is past the
    end. A 206 must start at the offset and hold exactly the requested
    bytes, cut at the object end.

    Args:
        resp: The streamed reply.
        url: The request URL.
        window: The requested bytes.
        spill: Takes the body of a 200; ``None`` leaves it unread.

    Returns:
        The bytes, or ``None`` to spool.

    Raises:
        StacError: For an error status or a 206 that does not match ``window``.
    """
    status = resp.status_code
    span = ContentRange.parse(resp.headers.get("content-range"))
    if status in {200, 203}:
        if spill:
            spill(resp.iter_bytes(), sized(resp))
        return None
    if status == httpx2.codes.RANGE_NOT_SATISFIABLE.value:
        if span is not None and span.start == span.stop:
            raise StacError(EIO, f"GET {bare(url)}: read past the end")
        return None
    if status != httpx2.codes.PARTIAL_CONTENT.value:
        fail("GET", url, status)
    return _partial(resp, url, window, span)


def _partial(
    resp: httpx2.Response, url: str, window: Window, span: ContentRange | None
) -> bytes:
    if span is None or span.start != window.start or span.stop == span.start:
        raise StacError(EIO, f"GET {bare(url)}: 206 without a matching Content-Range")
    end = window.stop if span.total is None else min(window.stop, span.total)
    data = body(resp, url, window.stop - window.start)
    if span.stop != end or len(data) != end - window.start:
        raise StacError(
            EIO,
            f"GET {bare(url)}: 206 with {len(data)} bytes, not {end - window.start}",
        )
    return data
