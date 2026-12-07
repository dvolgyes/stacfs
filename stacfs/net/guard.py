"""A network backend that refuses addresses of other categories at connect time (§9.3)."""

import socket
from collections.abc import Iterable
from errno import EACCES
from functools import partial

import httpcore2

from stacfs.errors import StacError
from stacfs.net.category import category
from stacfs.net.reach import Reach
from stacfs.net.shut import Shut
from stacfs.tally import Tally

type Options = Iterable[httpcore2.SOCKET_OPTION] | None


class Guard(httpcore2.SyncBackend):
    """Connect only to addresses of the allowed categories.

    The check applies to the address actually connected, after DNS
    resolution, so DNS rebinding cannot reach an internal service. TLS still
    verifies the host name, because the connection keeps its origin.

    :ivar allowed: The address categories that may be connected.
    :ivar tally: Counts the connections and the bytes received per host.
    """

    allowed: frozenset[Reach]
    tally: Tally

    def __init__(
        self, allowed: frozenset[Reach], *, tally: Tally | None = None
    ) -> None:
        """Create the backend.

        Args:
            allowed: The address categories that may be connected.
            tally: Counts the connections and the bytes received per host;
                ``None`` counts into a tally of its own.
        """
        super().__init__()
        self.allowed = allowed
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
            StacError: ``EACCES`` when no address of ``host`` is in an allowed
                category.
            httpcore2.ConnectError: When the name does not resolve.
        """
        try:
            infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise httpcore2.ConnectError(f"{host}: name not resolved") from exc
        addresses = [str(info[4][0]) for info in infos]
        allowed = [a for a in addresses if category(a) in self.allowed]
        if not allowed:
            raise StacError(
                EACCES, f"{host} resolves to no address this provider may reach"
            )
        stream = super().connect_tcp(
            allowed[0], port, timeout, local_address, socket_options
        )
        self.tally.host(host, "connections")
        return Shut(stream, partial(self.tally.received, host))
