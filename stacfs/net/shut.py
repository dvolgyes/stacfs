"""A network stream whose close also wakes a read blocked in another thread (§9.4)."""

import socket
import ssl
from collections.abc import Callable
from contextlib import suppress

import httpcore2


class Shut(httpcore2.NetworkStream):
    """Shut the socket down before closing it.

    A plain close does not wake a thread that waits in ``recv`` on the same
    socket, so a request in progress would wait for its timeout at unmount.

    :ivar _inner: The wrapped stream.
    :ivar _received: Counts the bytes read.
    """

    _inner: httpcore2.NetworkStream
    _received: Callable[[int], None]

    def __init__(
        self, inner: httpcore2.NetworkStream, received: Callable[[int], None]
    ) -> None:
        """Wrap a connected stream.

        Args:
            inner: The stream to wrap.
            received: Called with the size of each read.
        """
        self._inner = inner
        self._received = received

    def read(
        self,
        max_bytes: int,
        timeout: float | None = None,  # prr: noqa: PRR026
    ) -> bytes:
        """Read at most ``max_bytes``.

        Args:
            max_bytes: The most bytes to read.
            timeout: Seconds to wait; ``None`` waits without limit.

        Returns:
            The bytes read; empty at the end of the stream.
        """
        data = self._inner.read(max_bytes, timeout)
        self._received(len(data))
        return data

    def write(
        self,
        buffer: bytes,
        timeout: float | None = None,  # prr: noqa: PRR026
    ) -> None:
        """Write all of ``buffer``.

        Args:
            buffer: The bytes to write.
            timeout: Seconds to wait; ``None`` waits without limit.
        """
        self._inner.write(buffer, timeout)

    def close(self) -> None:
        """Shut the socket down in both directions, then close it.

        The plain ``socket`` method keeps an ``SSLSocket`` usable for the
        reader that it wakes, which then fails with a read error.
        """
        sock = self._inner.get_extra_info("socket")
        if isinstance(sock, socket.socket):
            with suppress(OSError):
                socket.socket.shutdown(sock, socket.SHUT_RDWR)
        self._inner.close()

    def start_tls(
        self,
        ssl_context: ssl.SSLContext,
        server_hostname: str | None = None,  # prr: noqa: PRR026
        timeout: float | None = None,  # prr: noqa: PRR026
    ) -> httpcore2.NetworkStream:
        """Start TLS on the stream.

        Args:
            ssl_context: The TLS settings.
            server_hostname: The name that the certificate must match.
            timeout: Seconds to wait; ``None`` waits without limit.

        Returns:
            The TLS stream, wrapped as well.
        """
        return Shut(
            self._inner.start_tls(ssl_context, server_hostname, timeout),
            self._received,
        )

    def get_extra_info(self, info: str) -> object:
        """Return the information of the wrapped stream.

        Args:
            info: The name of the information, such as ``socket``.

        Returns:
            The value of ``info``, or ``None``.
        """
        return self._inner.get_extra_info(info)
