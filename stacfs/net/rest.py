"""The rest of a partly read body, so the pool can keep its connection (§9.4)."""

from collections.abc import Iterator
from contextlib import suppress

import httpx2

KEEP = 1 << 20


def rest(resp: httpx2.Response, chunks: Iterator[bytes]) -> None:
    """Read what is left of a partly read body when it is at most :data:`KEEP` bytes.

    The rest must come from the iterator that read the start: a dropped
    iterator closes the reply, and the pool closes its connection. A body
    without ``Content-Length``, or with more left, is not read. A transport
    error while reading only closes the connection.

    Args:
        resp: The streamed reply.
        chunks: The iterator over its body that the caller stopped.
    """
    declared = resp.headers.get("content-length", "")
    if declared.isdigit() and int(declared) - resp.num_bytes_downloaded <= KEEP:
        with suppress(httpx2.TransportError):
            _ = sum(map(len, chunks))
