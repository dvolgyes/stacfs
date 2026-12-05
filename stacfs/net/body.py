"""A reply body read with a size limit (§9.3)."""

from errno import EIO

import httpx2

from stacfs.errors import StacError
from stacfs.net.bare import bare


def body(resp: httpx2.Response, url: str, limit: int) -> bytes:
    """Read a streamed body; ``EIO`` when it declares or holds more than ``limit`` bytes.

    Args:
        resp: The streamed reply.
        url: The request URL, for the error message.
        limit: The largest body accepted.

    Returns:
        The body.

    Raises:
        StacError: ``EIO`` when the body is larger than ``limit``.
    """
    declared = resp.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise StacError(EIO, f"{bare(url)}: larger than {limit} bytes")
    data = bytearray()
    for chunk in resp.iter_bytes():
        data += chunk
        if len(data) > limit:
            raise StacError(EIO, f"{bare(url)}: larger than {limit} bytes")
    return bytes(data)
