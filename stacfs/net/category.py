"""The category of one IP address (§9.3)."""

import ipaddress

from stacfs.net.reach import Reach

_NETWORKS = (
    (
        Reach.LOOPBACK,
        tuple(
            ipaddress.ip_network(n) for n in ("127.0.0.0/8", "0.0.0.0/32", "::1/128")
        ),
    ),
    (
        Reach.PRIVATE,
        tuple(
            ipaddress.ip_network(n)
            for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
        ),
    ),
)


def category(text: str) -> Reach | None:
    """Return the category of an IP address; ``None`` for one never reached.

    Link-local (including ``169.254.169.254``), shared, multicast, reserved,
    and the unspecified IPv6 address are never reached. An IPv4-mapped IPv6
    address is judged by its IPv4 address.

    Args:
        text: The address, optionally with an IPv6 zone.

    Returns:
        The category, or ``None``.
    """
    ip = ipaddress.ip_address(text.partition("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    for reach, networks in _NETWORKS:
        if any(ip in n for n in networks):
            return reach
    return Reach.PUBLIC if ip.is_global and not ip.is_multicast else None
