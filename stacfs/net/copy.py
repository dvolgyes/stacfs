"""A whole reply body copied to a file (§8.2)."""

from errno import EIO

import httpx2

from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.fail import fail
from stacfs.net.pour import pour
from stacfs.net.sink import Sink


def copy(resp: httpx2.Response, url: str, sink: Sink, limit: int) -> int:
    """Write the body of a 200 or 203 reply to ``sink``; return its length.

    Args:
        resp: The streamed reply.
        url: The request URL.
        sink: Takes the bytes.
        limit: The largest body accepted.

    Returns:
        The number of bytes written.

    Raises:
        StacError: For an error status, or ``EIO`` above ``limit``.
    """
    if resp.status_code not in {200, 203}:
        fail("GET", url, resp.status_code)
    declared = resp.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise StacError(EIO, f"{bare(url)}: larger than {limit} bytes")
    return pour(resp.iter_bytes(), url, sink, limit)
