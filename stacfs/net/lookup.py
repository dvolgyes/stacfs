"""The addresses of a host name, from the system resolver."""

import socket


def lookup(host: str) -> list[str]:
    """Return the addresses of ``host``; empty when the name does not resolve.

    Args:
        host: A host name.

    Returns:
        The addresses, in resolver order.
    """
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except socket.gaierror:
        return []
    return [str(info[4][0]) for info in infos]
