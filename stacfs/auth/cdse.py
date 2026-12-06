"""The Copernicus Data Space login with OpenID Connect (§9.2, D30)."""

import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from errno import EACCES, EIO

import httpx2

from stacfs.auth.account import Account
from stacfs.auth.renewal import Renewal, Run
from stacfs.auth.signed import Signed
from stacfs.auth.tokens import Tokens
from stacfs.errors import StacError

IDENTITY = (
    "https://identity.dataspace.copernicus.eu"
    "/auth/realms/CDSE/protocol/openid-connect/token"
)
UNSET = "CDSE login not configured"


class Cdse:
    """Bearer tokens for the Copernicus Data Space download host.

    The password grant runs at most once per token need; the refresh grant
    replaces a token ``margin`` seconds before it expires, in the background
    when a runner is given (:class:`Renewal`). A refused background refresh
    keeps the access token and leaves the next token to the password grant.
    A refused password
    grant disables the login until unmount, so that repetition cannot lock
    the account. Secrets stay in memory; errors give only the HTTP status
    and the OAuth error code.

    :ivar _client: HTTP client for the identity server; follows no redirects.
    :ivar _account: The account, or ``None`` when no login is configured.
    :ivar _url: The token endpoint.
    :ivar _renewal: When a token is replaced, and the background runs.
    :ivar _lock: Serializes the token requests of signing requests.
    :ivar _state: The tokens, or the reason the login is disabled.
    """

    _client: httpx2.Client
    _account: Account | None
    _url: str
    _renewal: Renewal
    _lock: threading.Lock
    _state: Tokens | str | None

    def __init__(
        self,
        client: httpx2.Client,
        account: Account | None,
        *,
        url: str = IDENTITY,
        margin: float = 300.0,
        clock: Callable[[], float] = time.time,
        run: Run | None = None,
    ) -> None:
        """Create the login; no request is sent yet.

        Args:
            client: HTTP client for the identity server.
            account: The account, or ``None`` when no login is configured.
            url: The token endpoint.
            margin: Seconds before expiry when a token is replaced.
            clock: POSIX seconds.
            run: Starts a job in the background; ``None`` replaces in the request.
        """
        self._client = client
        self._account = account
        self._url = url
        self._renewal = Renewal(margin, clock, run)
        self._lock = threading.Lock()
        self._state = None if account else UNSET

    def sign(self, url: str) -> Signed:
        """Add ``Authorization: Bearer`` with a valid access token.

        Args:
            url: The request URL.

        Returns:
            The request with the bearer header.

        Raises:
            StacError: ``EACCES`` when the login is not configured or refused.
        """
        renewal = self._renewal
        with self._lock:
            state = self._state
            now = renewal.now()
            if isinstance(state, str):
                raise StacError(EACCES, state)
            held = state
            due = (
                "late"
                if held is None
                else renewal.due(now, held.until - renewal.margin, held.until)
            )
            if due == "late" or held is None:
                held = self._fresh(self._account, held, now)
            elif due == "early" and held.renew_until - renewal.margin > now:
                current = held
                renewal.start(None, lambda: self._refresh(current))
        return Signed(url, (("Authorization", f"Bearer {held.access}"),))

    def renew(self) -> bool:
        """Drop the access token after a 401; return whether one retry can help."""
        with self._lock:
            if isinstance(self._state, Tokens):
                self._state = Tokens(
                    "", 0.0, self._state.refresh, self._state.renew_until
                )
            return not isinstance(self._state, str)

    def _fresh(
        self, account: Account | None, state: Tokens | None, now: float
    ) -> Tokens:
        if account is None:
            raise StacError(EACCES, UNSET)
        if state is not None and state.renew_until - self._renewal.margin > now:
            reply = self._post(
                {"grant_type": "refresh_token", "refresh_token": state.refresh}
            )
            if isinstance(reply, Tokens):
                self._state = reply
                return reply
        reply = self._post(
            {
                "grant_type": "password",
                "username": account.user,
                "password": account.password,
            }
        )
        if isinstance(reply, str):
            self._state = f"CDSE login refused: {reply}"
            raise StacError(EACCES, self._state)
        self._state = reply
        return reply

    def _refresh(self, state: Tokens) -> None:
        reply = self._post(
            {"grant_type": "refresh_token", "refresh_token": state.refresh}
        )
        with self._lock:
            if self._state is state:
                self._state = (
                    reply
                    if isinstance(reply, Tokens)
                    else replace(state, renew_until=0.0)
                )

    def _post(self, form: Mapping[str, str]) -> Tokens | str:
        try:
            resp = self._client.post(
                self._url,
                data={**form, "client_id": "cdse-public"},
                follow_redirects=False,
            )
        except httpx2.HTTPError:
            raise StacError(EIO, "CDSE login: identity server unreachable") from None
        try:
            data = resp.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            data = {}
        if resp.status_code != httpx2.codes.OK.value:
            code = data.get("error")
            reason = f"HTTP {resp.status_code}" + (
                f" {code}" if isinstance(code, str) and code.isidentifier() else ""
            )
            if code == "invalid_grant":
                reason += " (wrong credentials; two-factor accounts are not supported)"
            if 400 <= resp.status_code < 500:
                return reason
            raise StacError(EIO, f"CDSE login: {reason}")
        now = self._renewal.now()
        access, refresh = data.get("access_token"), data.get("refresh_token")
        life, renew = data.get("expires_in"), data.get("refresh_expires_in", 0)
        if not (
            isinstance(access, str)
            and isinstance(refresh, str)
            and isinstance(life, int)
            and isinstance(renew, int)
        ):
            raise StacError(
                EIO, "CDSE login: token response without tokens or lifetimes"
            )
        return Tokens(access, now + life, refresh, now + renew)
