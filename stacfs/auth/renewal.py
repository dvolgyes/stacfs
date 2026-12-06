"""When a token is replaced, and the background runs that replace it early (§9.2)."""

import threading
from collections.abc import Callable, Hashable
from functools import partial
from typing import Literal

GUARD = 30.0

type Due = Literal["fresh", "early", "late"]
type Run = Callable[[Callable[[], None]], None]


class Renewal:
    """The replacement times of a credential and its background runs.

    With a runner, a token is replaced in the background from ``margin``
    seconds before it expires, and requests keep the held token until
    :data:`GUARD` seconds before it expires; only then does a request wait
    for a new token. Without a runner, the request at ``margin`` seconds
    before expiry waits. One background run per key is in progress at a time.

    :ivar margin: Seconds before expiry when a token is replaced.
    :ivar now: The clock of the credential's expiry times.
    :ivar _run: Starts a job in the background; ``None`` replaces in the request.
    :ivar _lock: Guards ``_busy``.
    :ivar _busy: The keys whose background run is in progress.
    """

    margin: float
    now: Callable[[], float]
    _run: Run | None
    _lock: threading.Lock
    _busy: set[Hashable]

    def __init__(
        self, margin: float, clock: Callable[[], float], run: Run | None
    ) -> None:
        """Create the policy.

        Args:
            margin: Seconds before expiry when a token is replaced.
            clock: The clock of the credential's expiry times.
            run: Starts a job in the background; ``None`` replaces in the request.
        """
        self.margin = margin
        self.now = clock
        self._run = run
        self._lock = threading.Lock()
        self._busy = set()

    def due(self, now: float, renew: float, until: float) -> Due:
        """Return what a request at ``now`` does with a token.

        Args:
            now: The time of the request.
            renew: When the token is replaced.
            until: When the token expires.

        Returns:
            ``fresh``: use it; ``early``: use it and replace it in the
            background; ``late``: replace it before the request.
        """
        if now < renew:
            return "fresh"
        if self._run is None or now >= until - GUARD:
            return "late"
        return "early"

    def start(self, key: Hashable, job: Callable[[], None]) -> None:
        """Run ``job`` in the background unless a run for ``key`` is in progress.

        Args:
            key: Names the token that ``job`` replaces.
            job: Replaces the token; a failure keeps the held one.
        """
        if self._run is None:
            return
        with self._lock:
            if key in self._busy:
                return
            self._busy.add(key)
        self._run(partial(self._once, key, job))

    def _once(self, key: Hashable, job: Callable[[], None]) -> None:
        try:
            job()
        finally:
            with self._lock:
                self._busy.discard(key)
