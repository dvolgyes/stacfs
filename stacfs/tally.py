"""Live counts of the mount, for ``/.stac/stats.json`` (§12)."""

import json
import threading
import time
from collections import Counter

HOSTS = 256
OTHER = "(other hosts)"
NET = (
    "connections",
    "requests",
    "1xx",
    "2xx",
    "3xx",
    "4xx",
    "5xx",
    "failed",
    "received_bytes",
)
CACHE = ("hits", "fetched", "prefetched", "prefetch_used")


class Tally:
    """Thread-safe counts of requests per host and of block cache use.

    Host names come from catalog data, so at most :data:`HOSTS` hosts are
    counted by name; the others are counted together under :data:`OTHER`.

    :ivar _lock: Guards the counts.
    :ivar _hosts: Host name to its counts.
    :ivar _blocks: The counts of the block cache.
    :ivar _since: When counting started, in Unix seconds.
    """

    _lock: threading.Lock
    _hosts: dict[str, Counter[str]]
    _blocks: Counter[str]
    _since: float

    def __init__(self) -> None:
        """Start counting from zero."""
        self._lock = threading.Lock()
        self._hosts = {}
        self._blocks = Counter()
        self._since = time.time()

    def host(self, name: str, field: str) -> None:
        """Count one more ``field`` for the host ``name``.

        Args:
            name: The host name, without port or user info.
            field: One of :data:`NET`, except ``received_bytes``.
        """
        self._add(name, field, 1)

    def received(self, name: str, size: int) -> None:
        """Count ``size`` more bytes received from the host ``name``.

        Args:
            name: The host name, without port or user info.
            size: The bytes of one read from the socket.
        """
        self._add(name, "received_bytes", size)

    def blocks(self, field: str, *, amount: int = 1) -> None:
        """Add ``amount`` to the block cache count ``field``.

        Args:
            field: One of :data:`CACHE`.
            amount: The amount to add.
        """
        with self._lock:
            self._blocks[field] += amount

    def json(self) -> bytes:
        """Return the counts as indented JSON, hosts in name order."""
        with self._lock:
            hosts = {n: {f: c[f] for f in NET} for n, c in sorted(self._hosts.items())}
            blocks = {f: self._blocks[f] for f in CACHE}
        since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self._since))
        found = {"since": since, "hosts": hosts, "blocks": blocks}
        return json.dumps(found, indent=2).encode() + b"\n"

    def _add(self, name: str, field: str, amount: int) -> None:
        with self._lock:
            if name not in self._hosts and len(self._hosts) >= HOSTS:
                name = OTHER
            self._hosts.setdefault(name, Counter())[field] += amount
