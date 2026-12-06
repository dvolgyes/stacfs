"""Requests sent with retries and backoff (§9.4)."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from errno import EIO

import httpx2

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
        attempt = 0
        while True:
            attempt += 1
            last = attempt > self.net.retries
            now = datetime.now(UTC)
            try:
                resp = self.client.send(request, stream=True)
            except httpx2.TransportError as exc:
                if last:
                    raise StacError(
                        EIO, f"{request.method} {bare(url)}: {type(exc).__name__}"
                    ) from None
                self.sleep(
                    wait(attempt, None, limit=self.net.retry_after, now=now) or 0.0
                )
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
            self.sleep(delay)
