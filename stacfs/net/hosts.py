"""Concurrent request limits per host (§9.2, §15)."""

import threading
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Hosts:
    """One semaphore per host name, created on first use.

    :ivar limit: Default concurrent requests per host.
    :ivar named: Limits for named hosts, by lowercase host name.
    :ivar _gates: Host to semaphore.
    :ivar _lock: Guards ``_gates``.
    """

    limit: int
    named: Mapping[str, int]
    _gates: dict[str, threading.BoundedSemaphore] = field(
        default_factory=dict, init=False, repr=False
    )
    _lock: threading.Lock = field(
        default_factory=threading.Lock, init=False, repr=False
    )

    def gate(self, host: str) -> threading.BoundedSemaphore:
        """Return the semaphore of ``host``."""
        host = host.lower()
        with self._lock:
            gate = self._gates.get(host)
            if gate is None:
                gate = threading.BoundedSemaphore(self.named.get(host, self.limit))
                self._gates[host] = gate
            return gate
