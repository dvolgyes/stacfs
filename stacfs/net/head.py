"""The object size from a streamed HEAD reply (§8.3)."""

import httpx2

from stacfs.net.sized import sized


def head(resp: httpx2.Response, _url: str) -> int | None:
    """Return the object size that a streamed HEAD reply states.

    Reading the empty body ends the exchange, so the pool keeps the
    connection; a reply closed before its end also closes its connection.
    """
    _ = resp.read()
    return sized(resp)
