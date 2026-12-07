"""Planetary Computer SAS tokens per storage container (§9.2, D21)."""

import re
import time
from collections.abc import Callable
from errno import EACCES, EIO
from urllib.parse import parse_qs, quote, urlsplit

import httpx2

from stacfs.auth.expiry import expiry
from stacfs.auth.renewal import Renewal, Run
from stacfs.auth.signed import Signed
from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.sender import Sender

SAS_API = "https://planetarycomputer.microsoft.com/api/sas/v1/token"
_ACCOUNT = re.compile(r"[a-z0-9]{3,24}")
_CONTAINER = re.compile(r"[a-z0-9-]{3,63}")
_SUFFIX = ".blob.core.windows.net"


class Sas:
    """Sign Azure blob URLs with anonymous or keyed Planetary Computer tokens.

    Tokens are cached per ``(account, container)`` and replaced ``margin``
    seconds before they expire, in the background when a runner is given
    (:class:`Renewal`); one token request per container is in flight at a
    time. The subscription key goes only to the token endpoint.

    :ivar _sender: Sends token requests, with retries.
    :ivar _url: The token endpoint.
    :ivar _key: The optional subscription key.
    :ivar _tokens: ``(account, container)`` to ``(token, expiry time)``.
    :ivar _renewal: When tokens are replaced, and the background runs.
    """

    _sender: Sender
    _url: str
    _key: str | None
    _tokens: Memo[tuple[str, str], tuple[str, float]]
    _renewal: Renewal

    def __init__(
        self,
        sender: Sender,
        *,
        url: str = SAS_API,
        key: str | None = None,
        margin: float = 300.0,
        clock: Callable[[], float] = time.time,
        run: Run | None = None,
    ) -> None:
        """Create the signer.

        Args:
            sender: Sends token requests, with retries.
            url: The token endpoint.
            key: The optional subscription key.
            margin: Seconds before expiry when a token is replaced.
            clock: POSIX seconds.
            run: Starts a job in the background; ``None`` replaces in the request.
        """
        self._sender = sender
        self._url = url.rstrip("/")
        self._key = key
        self._tokens = Memo(Bound(items=4096))
        self._renewal = Renewal(margin, clock, run)

    def sign(self, url: str) -> Signed:
        """Add the container's token to a blob URL.

        A URL that is not a valid blob URL, or that already has ``sig``, is
        returned unchanged.

        Args:
            url: The request URL.

        Returns:
            The URL with the SAS query appended.
        """
        parts = urlsplit(url)
        host = parts.hostname or ""
        account = host.removesuffix(_SUFFIX)
        container = parts.path.lstrip("/").partition("/")[0]
        valid = (
            host.endswith(_SUFFIX)
            and _ACCOUNT.fullmatch(account)
            and _CONTAINER.fullmatch(container)
        )
        if not valid or "sig" in parse_qs(parts.query):
            return Signed(url)
        key = (account, container)
        found = self._tokens.find(key)
        if found is not None:
            renewal = self._renewal
            until = found[0][1]
            due = renewal.due(renewal.now(), until - renewal.margin, until)
            if due == "late":
                self._tokens.drop(key)
            elif due == "early":
                renewal.start(
                    key, lambda: self._tokens.put(key, self._fetch(account, container))
                )
        token = self._tokens.get(key, lambda: self._fetch(account, container))[0]
        return Signed(f"{url}{'&' if parts.query else '?'}{token}")

    def renew(self) -> bool:
        """A refused SAS read is not retried."""
        return False

    def _fetch(self, account: str, container: str) -> tuple[str, float]:
        url = f"{self._url}/{quote(account)}/{quote(container)}"
        headers = {"Ocp-Apim-Subscription-Key": self._key} if self._key else {}
        request = self._sender.client.build_request("GET", url, headers=headers)
        resp = self._sender.send(request, url)
        try:
            resp.read()
        finally:
            resp.close()
        if resp.status_code != httpx2.codes.OK.value:
            code = EACCES if resp.status_code in {401, 403} else EIO
            raise StacError(code, f"SAS token {bare(url)}: HTTP {resp.status_code}")
        try:
            data = resp.json()
        except ValueError:
            data = None
        token = data.get("token") if isinstance(data, dict) else None
        until = expiry(data.get("msft:expiry")) if isinstance(data, dict) else None
        if not isinstance(token, str) or until is None:
            raise StacError(
                EIO, f"SAS token {bare(url)}: no token or expiry with time zone"
            )
        return token, until
