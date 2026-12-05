"""Matching of request URLs against credential prefixes (§9.2)."""

from types import MappingProxyType
from urllib.parse import SplitResult, urlsplit

from stacfs.auth.credential import Credential

_PORTS = MappingProxyType({"http": 80, "https": 443})


def select(credentials: tuple[Credential, ...], url: str) -> Credential | None:
    """Return the credential with the longest prefix that covers ``url``.

    Scheme, host, and port must be equal, and the path must start with the
    prefix path at a ``/`` boundary. A ``*.`` host matches any host that ends
    with the rest at a label boundary, only for ``https``. A credential is not
    returned for an ``http`` URL unless it allows that.
    """
    target = urlsplit(url)
    found = [
        c
        for c in credentials
        if _covers(urlsplit(c.match), target)
        and (target.scheme != "http" or c.insecure)
    ]
    return max(found, key=lambda c: len(c.match), default=None)


def _covers(prefix: SplitResult, target: SplitResult) -> bool:
    host, other = prefix.hostname or "", target.hostname or ""
    if host.startswith("*."):
        hosts = prefix.scheme == "https" and other.endswith(host[1:])
    else:
        hosts = host == other
    ports = (prefix.port or _PORTS.get(prefix.scheme)) == (
        target.port or _PORTS.get(target.scheme)
    )
    path = prefix.path.rstrip("/")
    paths = target.path == path or target.path.startswith(f"{path}/")
    return prefix.scheme == target.scheme and hosts and ports and paths
