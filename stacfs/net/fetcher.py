"""HTTP requests under the URL policy, with credentials and checks (§8.2, §9)."""

import time
from collections.abc import Callable, Iterable
from contextlib import ExitStack
from errno import EACCES, EIO
from functools import partial

import httpx2

from stacfs.auth.credential import Credential
from stacfs.auth.prefix import select
from stacfs.auth.scheme import Auth
from stacfs.auth.signed import Signed
from stacfs.auth.storage import Storage
from stacfs.config.net import Net
from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.body import body
from stacfs.net.cloud import Cloud
from stacfs.net.copy import copy
from stacfs.net.drain import drain
from stacfs.net.fail import fail
from stacfs.net.head import head
from stacfs.net.hosts import Hosts
from stacfs.net.measure import Measure
from stacfs.net.moved import moved
from stacfs.net.pour import pour
from stacfs.net.ranged import ranged
from stacfs.net.relay import Relay
from stacfs.net.rest import KEEP
from stacfs.net.sender import Sender
from stacfs.net.sink import Sink
from stacfs.net.site import site
from stacfs.net.sized import sized
from stacfs.net.spill import Spill
from stacfs.net.split import split
from stacfs.net.streamed import streamed
from stacfs.net.window import Window
from stacfs.strict import loads

type Json = dict[str, object]

_MOVED = frozenset({301, 302, 303, 307, 308})
_IDENTITY = "identity"
_SERVER_ERROR = 500


class Fetcher:
    """Send requests that pass the URL policy, with retries and credentials.

    Redirects are followed by hand: each hop is checked and matched against
    the credentials again, so a credential never reaches another prefix. A
    redirect to another origin that ends in an HTML page is a login page,
    not data. Errors name URLs without their query and never chain the
    transport exception, whose text can hold a signed URL.

    :ivar _credentials: The credentials list.
    :ivar _net: Transport settings.
    :ivar _hosts: Concurrent request limits per host.
    :ivar _cloud: Maps anonymous object-store URLs to HTTPS.
    :ivar _relay: fsspec filesystems for credentialed object-store URLs.
    :ivar _sender: Sends requests with retries.
    :ivar _spill: Takes whole bodies that a request got without asking.
    """

    _credentials: tuple[Credential, ...]
    _net: Net
    _hosts: Hosts
    _cloud: Cloud
    _relay: Relay
    _sender: Sender
    _spill: Spill | None

    def __init__(
        self,
        client: httpx2.Client,
        credentials: tuple[Credential, ...],
        net: Net,
        *,
        sleep: Callable[[float], None] = time.sleep,
        spill: Spill | None = None,
        hosts: Hosts | None = None,
    ) -> None:
        """Create the fetcher.

        Args:
            client: HTTP client with a ``Guarded`` transport.
            credentials: The credentials list.
            net: Transport settings.
            sleep: Waits between retries.
            spill: Takes the whole body of a range read that the server
                answers with the object, and the small body of a plain GET
                that states a size; ``None`` leaves them unread.
            hosts: The per-host limits, to share them with the fetchers of
                other provider categories (§9.3); ``None`` creates them.
        """
        self._credentials = credentials
        self._net = net
        self._hosts = hosts or Hosts(net.connections, net.hosts)
        self._cloud = Cloud(client)
        self._relay = Relay()
        self._sender = Sender(client, net, sleep)
        self._spill = spill

    def json(self, url: str, *, payload: Json | None = None) -> Json:
        """Return the JSON object at ``url``; POST ``payload`` when given.

        Args:
            url: The document URL.
            payload: The JSON body of a POST.

        Returns:
            The decoded object.

        Raises:
            StacError: When the reply is not a JSON object within ``json_bytes``.
        """
        store = self._store(url)
        if store is not None:
            data = self._relay.read(url, store, None, self._net.json_bytes)
        else:
            method = "GET" if payload is None else "POST"
            data = self._exchange(method, url, payload, {}, self._document)
        try:
            value = loads(data)
        except ValueError:
            raise StacError(EIO, f"{bare(url)}: not JSON") from None
        if not isinstance(value, dict):
            raise StacError(EIO, f"{bare(url)}: JSON that is not an object")
        return value

    def read(self, url: str, window: Window) -> bytes | None:
        """Return the bytes of ``window``, or ``None`` when the server ignores ranges.

        When the server answers with the whole object, the body goes to the
        spill, so the spool needs no second request.

        Args:
            url: The object URL.
            window: The bytes to read.

        Returns:
            The bytes, or ``None`` when the object must be spooled.
        """
        store = self._store(url)
        if store is not None:
            return self._relay.read(url, store, window, window.stop - window.start)
        headers = {"Range": window.header(), "Accept-Encoding": _IDENTITY}
        spill = partial(self._spill, url) if self._spill else None
        consume = partial(ranged, window=window, spill=spill)
        return self._exchange("GET", url, None, headers, consume)

    def size(self, url: str) -> Measure:
        """Return the object size from HEAD, else from a one-byte read.

        When the one-byte read fails with a 5xx status, a plain GET states
        the size in its headers, and the measure says that range reads fail.
        Its body goes to the spill when it states no size or at most 1 MiB;
        a larger body is not read, and its connection closes.

        Args:
            url: The object URL.

        Returns:
            The size, ``None`` when no reply states it, and the range support.

        Raises:
            StacError: When the requests fail; ``ENOENT`` for 404 and 410.
        """
        store = self._store(url)
        if store is not None:
            return Measure(self._relay.size(url, store))
        plain = {"Accept-Encoding": _IDENTITY}
        found = self._exchange("HEAD", url, None, plain, head)
        if found is not None:
            return Measure(found)
        try:
            return Measure(
                self._exchange(
                    "GET", url, None, plain | {"Range": Window(0, 1).header()}, _loud
                )
            )
        except StacError as exc:
            if exc.status is None or exc.status < _SERVER_ERROR:
                raise
        spill = partial(self._spill, url) if self._spill else None
        whole = partial(_loud, spill=spill)
        return Measure(self._exchange("GET", url, None, plain, whole), ranged=False)

    def download(
        self,
        url: str,
        sink: Sink,
        limit: int,
        *,
        window: Window | None = None,
        background: bool = False,
    ) -> int:
        """Write the whole object, or the bytes of ``window``, to ``sink``.

        A window is one streamed closed range request (D34). The copy ends
        early when ``sink`` takes fewer bytes than it is given.

        Args:
            url: The object URL.
            sink: Takes the bytes.
            limit: The largest object accepted.
            window: The bytes to stream; the whole object when ``None``.
            background: A prefetch: it waits for a host slot while a normal
                request waits.

        Returns:
            The number of bytes that ``sink`` took.

        Raises:
            StacError: ``EIO`` when the store gives no range for ``window``.
        """
        store = self._store(url)
        if store is not None and window is None:
            return self._relay.download(url, store, sink, limit)
        if store is not None and window is not None:
            data = self._relay.read(url, store, window, window.stop - window.start)
            if data is None:
                raise StacError(EIO, f"{bare(url)}: no range")
            return pour((data,), url, sink, limit)
        if window is None:
            return self._exchange(
                "GET",
                url,
                None,
                {"Accept-Encoding": _IDENTITY},
                lambda r, u: copy(r, u, sink, limit),
            )
        headers = {"Range": window.header(), "Accept-Encoding": _IDENTITY}
        return self._exchange(
            "GET",
            url,
            None,
            headers,
            lambda r, u: streamed(r, u, window, sink),
            background=background,
        )

    def _store(self, url: str) -> Storage | None:
        found = select(self._credentials, url)
        return found.auth if found and isinstance(found.auth, Storage) else None

    def _auth(self, url: str) -> Auth | None:
        found = select(self._credentials, url)
        return None if found is None or isinstance(found.auth, Storage) else found.auth

    def _document(self, resp: httpx2.Response, url: str) -> bytes:
        if resp.status_code not in {200, 203}:
            fail(resp.request.method, url, resp.status_code)
        if resp.headers.get("content-type", "").startswith("text/html"):
            raise StacError(EIO, f"{bare(url)}: an HTML page, not JSON")
        return body(resp, url, self._net.json_bytes)

    def _exchange[T](
        self,
        method: str,
        url: str,
        payload: Json | None,
        headers: dict[str, str],
        consume: Callable[[httpx2.Response, str], T],
        *,
        background: bool = False,
    ) -> T:
        origin = site(url)
        renew = True
        for _ in range(self._net.redirects + 1):
            target = self._cloud.https(url)
            request, auth = self._request(method, target, payload, headers)
            with (
                self._hosts.gate(request.url.host).held(background=background),
                ExitStack() as stack,
            ):
                resp = self._sender.send(request, target)
                stack.callback(drain, resp)
                if resp.status_code in _MOVED and "location" in resp.headers:
                    url = moved(target, resp.headers["location"])
                    if resp.status_code == httpx2.codes.SEE_OTHER.value:
                        method, payload = "GET", None
                    continue
                if (
                    resp.status_code == httpx2.codes.UNAUTHORIZED.value
                    and auth
                    and renew
                ):
                    renew = False
                    if auth.renew():
                        continue
                _login(resp, target, origin)
                try:
                    return consume(resp, target)
                except httpx2.HTTPError as exc:
                    raise StacError(
                        EIO, f"{method} {bare(target)}: {type(exc).__name__}"
                    ) from None
        raise StacError(EIO, f"{method} {bare(url)}: too many redirects")

    def _request(
        self,
        method: str,
        url: str,
        payload: Json | None,
        headers: dict[str, str],
    ) -> tuple[httpx2.Request, Auth | None]:
        parts = split(url)
        if parts is None or parts.scheme not in {"http", "https"} or not parts.hostname:
            raise StacError(EACCES, f"{bare(url)}: scheme not allowed")
        auth = self._auth(url)
        signed = auth.sign(url) if auth else Signed(url)
        request = self._sender.client.build_request(
            method, signed.url, headers=headers | dict(signed.headers), json=payload
        )
        return request, auth


def _login(resp: httpx2.Response, url: str, origin: tuple[str, str]) -> None:
    crossed = site(url) != origin
    if crossed and resp.headers.get("content-type", "").startswith("text/html"):
        raise StacError(EACCES, f"{bare(url)}: redirected to a login page")


def _loud(
    resp: httpx2.Response,
    url: str,
    *,
    spill: Callable[[Iterable[bytes], int | None], None] | None = None,
) -> int | None:
    if resp.status_code not in {200, 203, 206}:
        fail("GET", url, resp.status_code)
    found = sized(resp)
    whole = resp.status_code in {200, 203}
    if spill and whole and (found is None or found <= KEEP):
        spill(resp.iter_bytes(), found)
    return found
