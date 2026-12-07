"""An httpx2 transport whose connections pass a ``Guard`` (§9.3, §9.4)."""

import httpcore2
import httpx2

from stacfs.net.guard import Guard
from stacfs.tally import Tally


class Guarded(httpx2.HTTPTransport):
    """An HTTP transport that connects through a ``Guard``.

    ``httpx2.HTTPTransport`` takes no network backend, so the constructor
    replaces its connection pool with one that uses the guard. Proxies from
    the environment are not used, because a proxy would hide the connected
    address. An idle connection stays in the pool for 90 s, so a reader that
    pauses between files does not pay a new TLS handshake; a connection that
    the server closed first is not reused.

    Each request is counted in the guard's tally, by host and by status
    class; a request that ends without a reply, for any reason, counts as
    ``failed``.

    :ivar _pool: The connection pool, with the guard as network backend.
    :ivar _tally: The guard's tally.
    """

    _pool: httpcore2.ConnectionPool | httpcore2.HTTPProxy | httpcore2.SOCKSProxy
    _tally: Tally

    def __init__(self, guard: Guard, *, connections: int = 64) -> None:
        """Create the transport.

        Args:
            guard: The network backend that checks each connected address.
            connections: Most open connections in the pool.
        """
        context = httpx2.create_ssl_context(trust_env=False)
        super().__init__(verify=context, trust_env=False)
        self._pool = httpcore2.ConnectionPool(
            ssl_context=context,
            max_connections=connections,
            max_keepalive_connections=connections,
            keepalive_expiry=90.0,
            network_backend=guard,
        )
        self._tally = guard.tally

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        """Send ``request`` and count it.

        Args:
            request: The request.

        Returns:
            The reply, its body not read yet.
        """
        host = request.url.host
        self._tally.host(host, "requests")
        reply = None
        try:
            reply = super().handle_request(request)
        finally:
            self._tally.host(
                host, "failed" if reply is None else f"{reply.status_code // 100}xx"
            )
        return reply
