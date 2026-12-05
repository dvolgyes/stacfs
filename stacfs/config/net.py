"""Transport settings (§9.3, §9.4)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

MIB = 1024 * 1024
HOSTS: Mapping[str, int] = MappingProxyType({"download.dataspace.copernicus.eu": 4})


@dataclass(frozen=True)
class Net:
    """How the transport talks to servers.

    :ivar timeout: Seconds per connect, read, and write.
    :ivar retries: Most retries of a request (``max_retries``).
    :ivar retry_after: Longest ``Retry-After`` honored, in seconds.
    :ivar redirects: Most redirects followed per request.
    :ivar json_bytes: Largest JSON response accepted (``max_json_bytes``).
    :ivar connections: Most concurrent requests per host.
    :ivar hosts: Lower concurrency limits for named hosts.
    """

    timeout: float = 30.0
    retries: int = 3
    retry_after: float = 60.0
    redirects: int = 5
    json_bytes: int = 64 * MIB
    connections: int = 16
    hosts: Mapping[str, int] = field(default=HOSTS)
