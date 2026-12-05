"""The object size from a reply (§8.3)."""

import httpx2

from stacfs.net.content_range import ContentRange


def sized(resp: httpx2.Response) -> int | None:
    """Return the object size of a 200, 203, or 206 reply; ``None`` if not stated.

    A 206 states the size in ``Content-Range``; the others in
    ``Content-Length``. A size of 0 is not reported (§8.3).
    """
    if resp.status_code == httpx2.codes.PARTIAL_CONTENT.value:
        span = ContentRange.parse(resp.headers.get("content-range"))
        size = None if span is None else span.total
    elif resp.status_code in {200, 203}:
        text = resp.headers.get("content-length", "")
        size = int(text) if text.isdigit() else None
    else:
        size = None
    return size or None
