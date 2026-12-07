"""An HTTP transport whose connection pool connects through a ``Guard`` (§9.4)."""

import httpcore2
import httpx2

from stacfs.net.guard import Guard


class Pooled(httpx2.HTTPTransport):
    """An HTTP transport whose connection pool connects through a ``Guard``.

    ``httpx2.HTTPTransport`` takes no network backend, so the constructor
    replaces its connection pool with one that uses the guard. Proxies from
    the environment are not used, because a proxy would hide the connected
    address. An idle connection stays in the pool for 90 s, so a reader that
    pauses between files does not pay a new TLS handshake; a connection that
    the server closed first is not reused.

    :ivar _pool: The connection pool, with the guard as network backend.
    """

    _pool: httpcore2.ConnectionPool | httpcore2.HTTPProxy | httpcore2.SOCKSProxy

    def __init__(self, guard: Guard, *, connections: int) -> None:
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
