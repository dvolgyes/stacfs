"""The origin of a URL, for same-origin checks (§5.1)."""

from types import MappingProxyType
from urllib.parse import urlsplit

_PORTS = MappingProxyType({"http": 80, "https": 443})


def origin(url: str) -> tuple[str, str, int | None]:
    """Return the scheme, lowercase host, and port of ``url``; default ports are explicit."""
    parts = urlsplit(url)
    return parts.scheme, (parts.hostname or ""), parts.port or _PORTS.get(parts.scheme)
