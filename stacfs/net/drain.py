"""The end of a streamed reply, so the pool can keep its connection (§9.4)."""

from contextlib import suppress

import httpx2

SMALL = 65536


def drain(resp: httpx2.Response) -> None:
    """Close a streamed reply; read a small unread body to its end first.

    The pool keeps a connection only when the body was read to its end:
    a redirect, an error reply, a retried reply, or an unread one-byte
    range would close it. A body that declares or holds more than ``SMALL``
    bytes, or that was read in part, is not read further, and its
    connection closes. A transport error while reading only closes it.

    Args:
        resp: The streamed reply.
    """
    declared = resp.headers.get("content-length", "")
    small = not declared.isdigit() or int(declared) <= SMALL
    if small and not resp.is_stream_consumed and not resp.is_closed:
        seen = 0
        with suppress(httpx2.TransportError):
            for chunk in resp.iter_raw():
                seen += len(chunk)
                if seen > SMALL:
                    break
    resp.close()
