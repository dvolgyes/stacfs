"""A range reply streamed to a sink (§8.7, D34)."""

from errno import EIO

import httpx2

from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.content_range import ContentRange
from stacfs.net.fail import fail
from stacfs.net.pour import pour
from stacfs.net.rest import rest
from stacfs.net.sink import Sink
from stacfs.net.window import Window


def streamed(resp: httpx2.Response, url: str, window: Window, sink: Sink) -> int:
    """Write the body of a 206 reply for ``window`` to ``sink``.

    The reply must start at the window start and end within it; a server
    that ignores Range fails, because the bytes before the start would have
    to be read. The copy ends early when ``sink`` takes fewer bytes than it
    is given; the rest of the reply is then read when it is at most
    1 MiB, so the connection stays.

    Args:
        resp: The streamed reply.
        url: The request URL.
        window: The requested bytes.
        sink: Takes the bytes.

    Returns:
        The number of bytes that ``sink`` took.

    Raises:
        StacError: For an error status or a reply that does not match ``window``.
    """
    status = resp.status_code
    if status in {200, 203}:
        raise StacError(EIO, f"GET {bare(url)}: the server ignores Range")
    if status != httpx2.codes.PARTIAL_CONTENT.value:
        fail("GET", url, status)
    span = ContentRange.parse(resp.headers.get("content-range"))
    if (
        span is None
        or span.start != window.start
        or not span.start < span.stop <= window.stop
    ):
        raise StacError(EIO, f"GET {bare(url)}: 206 without a matching Content-Range")
    chunks = resp.iter_bytes()
    took = pour(chunks, url, sink, window.stop - window.start)
    rest(resp, chunks)
    return took
