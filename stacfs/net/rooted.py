"""The category of a provider root, decided once at mount (§3.1, §9.3)."""

import ipaddress
from collections.abc import Callable
from pathlib import Path

from stacfs.invalid import Invalid
from stacfs.net.category import category
from stacfs.net.reach import Reach
from stacfs.net.split import split

_STORES = frozenset({"s3", "gs", "az"})


def rooted(target: str | Path, resolve: Callable[[str], list[str]]) -> Reach | Invalid:
    """Return the category of a provider root, or why it refuses the mount.

    A local root file is loopback. An object-store root is public; it is not
    resolved, because its host is a bucket. A root host is resolved once; its
    category is the highest among its addresses that may be reached at all.
    A root that does not resolve, or resolves only to addresses that are
    never reached, refuses the mount. A plain HTTP root must be loopback or
    private. Later requests check each connected address again (§9.3).

    Args:
        target: The root URL or the local root file.
        resolve: Returns the addresses of a host name; empty when it does not
            resolve.

    Returns:
        The category, or why the root cannot be mounted.
    """
    if isinstance(target, Path):
        return Reach.LOOPBACK
    parts = split(target)
    scheme = parts.scheme if parts else ""
    if scheme in _STORES:
        return Reach.PUBLIC
    host = parts.hostname if parts else None
    if scheme not in {"http", "https"} or not host:
        return Invalid(f"scheme {scheme or '(none)'} is not allowed for a root")
    addresses = [host] if _literal(host) else resolve(host)
    found = {c for a in addresses if (c := category(a)) is not None}
    if not found:
        reason = "resolves to no usable address" if addresses else "does not resolve"
        return Invalid(f"{host} {reason}")
    if scheme == "http" and max(found) is Reach.PUBLIC:
        return Invalid(f"{host}: http is only for loopback and private roots")
    return max(found)


def _literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return False
    return True
