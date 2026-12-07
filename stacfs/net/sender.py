"""Requests sent with retries and backoff (§9.4)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from errno import EIO

import httpx2
from loguru import logger

from stacfs.config.net import Net
from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.drain import drain
from stacfs.net.retry import RETRY, wait


@dataclass(frozen=True)
class Sender:
    """Send a request again after a connection error or a retryable status.

    :ivar client: The HTTP client.
    :ivar net: Retry count and the longest accepted ``Retry-After``.
    :ivar sleep: Waits between attempts.
    """

    client: httpx2.Client
    net: Net
    sleep: Callable[[float], None]

    def send(self, request: httpx2.Request, url: str) -> httpx2.Response:
        """Return the streamed reply; the caller closes it.

        A retryable status is returned as is after the last attempt, or when
        ``Retry-After`` asks for a longer wait than allowed.

        Args:
            request: The request.
            url: The URL before signing, for error messages.

        Returns:
            The reply.

        Raises:
            StacError: ``EIO`` when the last attempt fails to connect; the
                transport exception is not chained, as its text holds the URL.
        """
        shown = f"{request.method} {bare(url)}"
        logger.debug("{} {}", shown, request.headers.get("range", ""))
        attempt = 0
        while True:
            attempt += 1
            last = attempt > self.net.retries
            now = datetime.now(UTC)
            try:
                resp = self.client.send(request, stream=True)
            except httpx2.TransportError as exc:
                if last:
                    raise StacError(EIO, f"{shown}: {type(exc).__name__}") from None
                delay = wait(attempt, None, limit=self.net.retry_after, now=now) or 0.0
                self._retry(shown, type(exc).__name__, attempt, delay)
                continue
            after = resp.headers.get("retry-after")
            delay = (
                None
                if last
                else wait(attempt, after, limit=self.net.retry_after, now=now)
            )
            if resp.status_code not in RETRY or delay is None:
                return resp
            drain(resp)
            self._retry(shown, f"HTTP {resp.status_code}", attempt, delay)

    def _retry(self, shown: str, why: str, attempt: int, delay: float) -> None:
        logger.warning(
            "{}: {}; retry {} of {} in {:.1f} s",
            shown,
            why,
            attempt,
            self.net.retries,
            delay,
        )
        self.sleep(delay)
