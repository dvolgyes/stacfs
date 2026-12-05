"""The object cache in front of a backend (§13)."""

from stacfs.backends.capabilities import Capabilities
from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.page import Page
from stacfs.backends.protocol import Backend
from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.config.lifetimes import Lifetimes
from stacfs.invalid import Invalid
from stacfs.query.model import Query

OBJECTS = 4096


class Cached:
    """A backend whose documents are kept for their lifetime.

    The root, the collection list, collections, and queryables live
    ``meta_ttl_seconds``; items live ``item_ttl_seconds``. Each cache holds at most ``OBJECTS``
    entries, least recently used first out. A missing document is kept like
    a found one. Search pages are not kept, but their items fill the item
    cache unless the query restricts ``fields``.

    :ivar _backend: Serves every miss.
    :ivar _root: The root document and the capabilities.
    :ivar _listing: The collection list.
    :ivar _colls: Collections by ID.
    :ivar _items: Items by collection and item ID.
    :ivar _queryables: Queryables of the source (key ``()``) and of collections.
    """

    _backend: Backend
    _root: Memo[str, tuple[Doc, Capabilities]]
    _listing: Memo[str, tuple[Doc, ...]]
    _colls: Memo[str, Doc | None]
    _items: Memo[tuple[str, str], Doc | None]
    _queryables: Memo[tuple[str, ...], Doc | None]

    def __init__(self, backend: Backend, lifetimes: Lifetimes) -> None:
        """Create empty caches.

        Args:
            backend: Serves every miss.
            lifetimes: The ``item`` and ``meta`` lifetimes.
        """
        meta = Bound(ttl=lifetimes.meta, items=OBJECTS)
        self._backend = backend
        self._root = Memo(Bound(ttl=lifetimes.meta, items=1))
        self._listing = Memo(Bound(ttl=lifetimes.meta, items=1))
        self._colls = Memo(meta)
        self._items = Memo(Bound(ttl=lifetimes.item, items=OBJECTS))
        self._queryables = Memo(meta)

    def root(self) -> Doc:
        """Return the cached root document."""
        return self._root.get("", self._fresh)[0]

    def capabilities(self) -> Capabilities:
        """Return the capabilities, cached with the root."""
        return self._root.get("", self._fresh)[1]

    def collections(self) -> tuple[Doc, ...]:
        """Return the cached collection list."""
        return self._listing.get("", self._backend.collections)

    def collection(self, cid: str) -> Doc | None:
        """Return the cached collection ``cid``."""
        return self._colls.get(cid, lambda: self._backend.collection(cid))

    def item(self, cid: str, iid: str) -> Doc | None:
        """Return the cached item ``iid`` of collection ``cid``."""
        return self._items.get((cid, iid), lambda: self._backend.item(cid, iid))

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        """Return one search page; its items fill the item cache.

        Items of a query that restricts ``fields`` are partial and stay out.
        """
        page = self._backend.search(query, cursor)
        if isinstance(page, Invalid) or any(k == "fields" for k, _ in query.extra):
            return page
        for doc in page.items:
            cid, iid = doc.get("collection"), doc.get("id")
            if isinstance(cid, str) and isinstance(iid, str):
                self._items.put((cid, iid), doc)
        return page

    def queryables(self, cid: str | None) -> Doc | None:
        """Return the cached queryables of the source or of collection ``cid``."""
        key = () if cid is None else (cid,)
        return self._queryables.get(key, lambda: self._backend.queryables(cid))

    def _fresh(self) -> tuple[Doc, Capabilities]:
        return self._backend.root(), self._backend.capabilities()
