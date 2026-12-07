"""An httpx2 transport whose connections pass a ``Guard`` (§9.3, §9.4)."""

from errno import EACCES

import httpx2

from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.guard import Guard
from stacfs.net.pooled import Pooled
from stacfs.net.reach import Reach, reachable
from stacfs.tally import Tally


class Guarded(httpx2.BaseTransport):
    """An HTTP transport for the providers of one category.

    Each scheme has its own connection pool, whose ``Guard`` allows the
    address categories that :func:`reachable` gives for the category and the
    scheme; a request whose scheme reaches nothing is refused with
    ``EACCES``. Pools are never shared between categories, so a connection
    made for a loopback provider is never reused for a public one.

    Each request is counted in the tally, by host and by status class; a
    request that ends without a reply, for any reason, counts as ``failed``.

    :ivar _pools: Scheme to its transport.
    :ivar _tally: Counts requests, connections, and bytes per host.
    """

    _pools: dict[str, Pooled]
    _tally: Tally

    def __init__(
        self, reach: Reach, *, tally: Tally | None = None, connections: int = 64
    ) -> None:
        """Create the transport.

        Args:
            reach: The category of the providers that use it.
            tally: Counts requests, connections, and bytes per host; ``None``
                counts into a tally of its own.
            connections: Most open connections in each pool.
        """
        self._tally = tally or Tally()
        self._pools = {
            scheme: Pooled(Guard(allowed, tally=self._tally), connections=connections)
            for scheme in ("https", "http")
            if (allowed := reachable(reach, scheme))
        }

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        """Send ``request`` through the pool of its scheme, and count it.

        Args:
            request: The request.

        Returns:
            The reply, its body not read yet.

        Raises:
            StacError: ``EACCES`` when the scheme is not allowed for this
                category.
        """
        host = request.url.host
        self._tally.host(host, "requests")
        reply = None
        try:
            pool = self._pools.get(request.url.scheme)
            if pool is None:
                raise StacError(
                    EACCES,
                    f"{bare(str(request.url))}: {request.url.scheme} not allowed",
                )
            reply = pool.handle_request(request)
        finally:
            self._tally.host(
                host, "failed" if reply is None else f"{reply.status_code // 100}xx"
            )
        return reply

    def close(self) -> None:
        """Close every pool."""
        for pool in self._pools.values():
            pool.close()
