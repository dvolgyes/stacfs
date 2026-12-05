"""The STAC API backend (§14)."""

import json
from collections.abc import Callable
from functools import partial
from urllib.parse import quote

from stacfs.backends.absent import absent
from stacfs.backends.capabilities import Capabilities
from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.follow import follow
from stacfs.backends.items_url import items_url
from stacfs.backends.load import load
from stacfs.backends.page import PAGE_SIZE, Page
from stacfs.backends.reply import reply
from stacfs.backends.search_body import search_body
from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.compact import dumps
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.net.fetcher import Fetcher
from stacfs.query.model import Query

_NOT_IMPLEMENTED = 501


class Api:
    """A STAC API, read through one ``Fetcher``.

    :ivar _fetcher: Sends every request.
    :ivar _url: The API URL without a trailing slash.
    :ivar _landing: The landing page, kept for ``meta_ttl_seconds``.
    :ivar _pages: Most pages of ``/collections`` that are read.
    :ivar _log: Receives problems for the error log.
    """

    _fetcher: Fetcher
    _url: str
    _landing: Memo[str, Doc]
    _pages: int
    _log: Callable[[str], None]

    def __init__(
        self,
        fetcher: Fetcher,
        url: str,
        *,
        ttl: float = 300.0,
        pages: int = 100,
        log: Callable[[str], None] = lambda _: None,
    ) -> None:
        """Create the backend; no request is sent before the first call.

        Args:
            fetcher: Sends every request.
            url: The landing page URL.
            ttl: Seconds the landing page is kept.
            pages: Most pages of ``/collections`` that are read.
            log: Receives problems for the error log.
        """
        self._fetcher = fetcher
        self._url = url.rstrip("/")
        self._landing = Memo(Bound(ttl=ttl, items=1))
        self._pages = pages
        self._log = log

    def root(self) -> Doc:
        """Return the landing page; after a 404, it is requested with a trailing slash."""
        return self._landing.get("", self._root)

    def capabilities(self) -> Capabilities:
        """Return the capabilities from the landing page's ``conformsTo``."""
        return Capabilities.parse(self.root().get("conformsTo"))

    def collections(self) -> tuple[Doc, ...]:
        """Return every collection, following ``next`` links of ``/collections``."""
        found: dict[str, Doc] = {}
        url, seen = f"{self._url}/collections", set[str]()
        for _ in range(self._pages):
            seen.add(url)
            doc = load(self._fetcher, url)
            _merge(found, doc.get("collections"), self._log)
            nxt = follow(doc, self._url, None)
            if isinstance(nxt, str):
                self._log(f"collections: {nxt}")
            if not isinstance(nxt, Cursor) or nxt.url in seen:
                return tuple(found.values())
            url = nxt.url
        self._log(f"collections: more than {self._pages} pages; the rest is not listed")
        return tuple(found.values())

    def collection(self, cid: str) -> Doc | None:
        """Return ``/collections/{cid}``, or ``None`` after a 404."""
        return self._find(f"{self._url}/collections/{quote(cid, safe='')}", cid)

    def item(self, cid: str, iid: str) -> Doc | None:
        """Return ``/collections/{cid}/items/{iid}``, or ``None`` after a 404."""
        path = f"collections/{quote(cid, safe='')}/items/{quote(iid, safe='')}"
        return self._find(f"{self._url}/{path}", iid)

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        """Return one page: ``POST /search`` with item search, else the items endpoint.

        A collection whose items endpoint answers 501 has no items.
        """
        if cursor is None:
            first = _first(query, self.capabilities(), self._url)
            if isinstance(first, Invalid):
                return first
            cursor = first
        payload = json.loads(cursor.body or "{}") if cursor.method == "POST" else None
        try:
            doc = load(self._fetcher, cursor.url, payload=payload)
        except StacError as err:
            if err.status == _NOT_IMPLEMENTED and cursor.method == "GET":
                return Page(())
            raise
        return reply(doc, follow(doc, self._url, cursor.body))

    def queryables(self, cid: str | None) -> Doc | None:
        """Return ``/queryables`` or ``/collections/{cid}/queryables``; ``None`` after a 404.

        The document is a JSON Schema, not a STAC object, so it is not normalized.
        """
        path = "" if cid is None else f"/collections/{quote(cid, safe='')}"
        return absent(self._fetcher.json, f"{self._url}{path}/queryables")

    def _root(self) -> Doc:
        found = absent(partial(load, self._fetcher), self._url)
        return load(self._fetcher, f"{self._url}/") if found is None else found

    def _find(self, url: str, ident: str) -> Doc | None:
        doc = absent(partial(load, self._fetcher), url)
        return doc if doc is not None and doc.get("id") == ident else None


def _first(query: Query, caps: Capabilities, url: str) -> Cursor | Invalid:
    if caps.search:
        body = search_body(query, caps, PAGE_SIZE)
        return (
            body
            if isinstance(body, Invalid)
            else Cursor(f"{url}/search", "POST", dumps(body))
        )
    found = items_url(query, url, PAGE_SIZE)
    return found if isinstance(found, Invalid) else Cursor(found)


def _merge(found: dict[str, Doc], entries: object, log: Callable[[str], None]) -> None:
    for entry in entries if isinstance(entries, list) else []:
        cid = entry.get("id") if isinstance(entry, dict) else None
        if not isinstance(cid, str):
            continue
        if cid in found:
            log(f"collections: {cid} listed twice; the first is used")
        else:
            found[cid] = entry
