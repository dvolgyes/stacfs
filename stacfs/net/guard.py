"""A network backend that refuses non-public addresses at connect time (§9.3)."""

import socket
from collections.abc import Iterable
from errno import EACCES
from functools import partial

import httpcore2

from stacfs.errors import StacError
from stacfs.net.address import public
from stacfs.net.shut import Shut
from stacfs.tally import Tally

type Options = Iterable[httpcore2.SOCKET_OPTION] | None


class Guard(httpcore2.SyncBackend):
    """Connect only to public addresses, except for trusted hosts.

    The check applies to the address actually connected, after DNS
    resolution, so DNS rebinding cannot reach an internal service. TLS still
    verifies the host name, because the connection keeps its origin.

    :ivar trusted: Host names that may resolve to any address: the hosts of
        provider roots and ``allow_private_hosts``.
    :ivar tally: Counts the connections and the bytes received per host.
    """

    trusted: frozenset[str]
    tally: Tally

    def __init__(self, trusted: frozenset[str], *, tally: Tally | None = None) -> None:
        """Create the backend.

        Args:
            trusted: Host names, lowercase, that may resolve to any address.
            tally: Counts the connections and the bytes received per host;
                ``None`` counts into a tally of its own.
        """
        super().__init__()
        self.trusted = trusted
        self.tally = tally or Tally()

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # prr: noqa: PRR026
        local_address: str | None = None,  # prr: noqa: PRR026
        socket_options: Options = None,  # prr: noqa: PRR026
    ) -> httpcore2.NetworkStream:
        """Resolve ``host`` and connect to its first permitted address.

        Args:
            host: The host name or address literal.
            port: The TCP port.
            timeout: Connect timeout in seconds.
            local_address: Local address to bind.
            socket_options: Socket options for the connection.

        Returns:
            The connected stream; its close also wakes a blocked read.

        Raises:
            StacError: ``EACCES`` when no address of ``host`` is permitted.
            httpcore2.ConnectError: When the name does not resolve.
        """
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise httpcore2.ConnectError(f"{host}: name not resolved") from exc
        addresses = [str(info[4][0]) for info in infos]
        allowed = [a for a in addresses if host.lower() in self.trusted or public(a)]
        if not allowed:
            raise StacError(EACCES, f"{host} resolves to a non-public address")
        stream = super().connect_tcp(
            allowed[0], port, timeout, local_address, socket_options
        )
        self.tally.host(host, "connections")
        return Shut(stream, partial(self.tally.received, host))
