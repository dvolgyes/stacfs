"""Addresses that a URL from catalog data may reach (§9.3)."""

import ipaddress


def public(text: str) -> bool:
    """Return whether an IP address is a globally routable unicast address.

    Loopback, link-local, private, shared, unique-local, multicast, reserved,
    and unspecified addresses are not public. An IPv4-mapped IPv6 address is
    judged by its IPv4 address.
    """
    ip = ipaddress.ip_address(text.partition("%")[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast
