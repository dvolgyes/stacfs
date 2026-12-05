"""The static catalog backend (§4.3, §14)."""

from collections.abc import Callable
from errno import EIO
from functools import partial
from pathlib import Path
from urllib.parse import quote, urljoin

from stacfs.backends.absent import absent
from stacfs.backends.capabilities import Capabilities
from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.load import load
from stacfs.backends.local import local
from stacfs.backends.local_query import local_query
from stacfs.backends.page import PAGE_SIZE, Page
from stacfs.backends.tree import Tree
from stacfs.backends.walk import walk
from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.net.fetcher import Fetcher
from stacfs.query.model import Query
from stacfs.stac.normalize import normalize

_ROOTS = frozenset({"Catalog", "Collection"})


class Static:
    """A static catalog or collection, remote or in a local file.

    :ivar _fetcher: Loads every remote document.
    :ivar _target: The root URL, or the path of a local root.
    :ivar _tree: The walk result, kept for ``meta_ttl_seconds``.
    :ivar _index: ``(collection, item ID)`` to the item URL, filled by reads.
    :ivar _scan: Most documents loaded by one walk, search, or lookup.
    :ivar _limit: Most bytes of a local root document.
    :ivar _log: Receives problems for the error log.
    """

    _fetcher: Fetcher
    _target: str | Path
    _tree: Memo[str, Tree]
    _index: Memo[tuple[str, str], str]
    _scan: int
    _limit: int
    _log: Callable[[str], None]

    def __init__(
        self,
        fetcher: Fetcher,
        target: str | Path,
        *,
        ttl: float = 300.0,
        scan: int = 10_000,
        limit: int = 64 * 1024 * 1024,
        log: Callable[[str], None] = lambda _: None,
    ) -> None:
        """Create the backend; nothing is loaded before the first call.

        Args:
            fetcher: Loads every remote document.
            target: The root URL, or the absolute path of a local root.
            ttl: Seconds the walk result is kept.
            scan: Most documents loaded by one walk, search, or lookup.
            limit: Most bytes of a local root document.
            log: Receives problems for the error log.
        """
        self._fetcher = fetcher
        self._target = target
        self._tree = Memo(Bound(ttl=ttl, items=1))
        self._index = Memo(Bound(items=100_000))
        self._scan = scan
        self._limit = limit
        self._log = log

    def root(self) -> Doc:
        """Return the root Catalog or Collection.

        Returns:
            The normalized root document.

        Raises:
            StacError: ``EIO`` when the root is neither.
        """
        if isinstance(self._target, Path):
            doc = normalize(local(self._target, self._limit), self._target).doc
        else:
            doc = load(self._fetcher, self._target)
        if doc.get("type") not in _ROOTS:
            raise StacError(EIO, "the root is neither a Catalog nor a Collection")
        return doc

    def capabilities(self) -> Capabilities:
        """Return no capabilities: every query is evaluated locally."""
        return Capabilities()

    def collections(self) -> tuple[Doc, ...]:
        """Return every collection reachable through child links."""
        return tuple(self._tree.get("", self._fresh).collections.values())

    def collection(self, cid: str) -> Doc | None:
        """Return the collection ``cid`` found by the walk."""
        return self._tree.get("", self._fresh).collections.get(cid)

    def item(self, cid: str, iid: str) -> Doc | None:
        """Find an item: the ID index, the best-practice layout, then a bounded scan."""
        tree = self._tree.get("", self._fresh)
        if cid not in tree.collections:
            return None
        hit = self._index.find((cid, iid))
        for url in (*(hit or ()), *_guess(tree.urls[cid], iid)):
            found = absent(partial(load, self._fetcher), url)
            if found is not None and found.get("id") == iid:
                return _own(found, cid)
        for url in tree.items[cid][: self._scan]:
            found = self._read(cid, url)
            if found.get("id") == iid:
                return found
        return None

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        """Return the next slice of ``PAGE_SIZE`` items in traversal order.

        Only collection and ID constraints are evaluated locally.
        """
        refused = local_query(query)
        if refused is not None:
            return refused
        bounds = query.bounds
        tree = self._tree.get("", self._fresh)
        refs = [
            (cid, url)
            for cid in tree.collections
            if bounds.collections is None or cid in bounds.collections
            for url in tree.items[cid]
        ]
        start = cursor.offset if cursor else 0
        stop = min(len(refs), start + self._scan)
        items: list[Doc] = []
        pos = start
        while pos < stop and len(items) < PAGE_SIZE:
            doc = self._read(*refs[pos])
            pos += 1
            if bounds.ids is None or doc.get("id") in bounds.ids:
                items.append(doc)
        nxt = Cursor(offset=pos) if pos < len(refs) and items else None
        exact = bounds.ids is None
        return Page(
            tuple(items),
            nxt,
            len(refs) if exact else None,
            "exact" if exact else "unknown",
        )

    def queryables(self, cid: str | None) -> Doc | None:
        """Return ``None``: a static catalog has no queryables."""
        del cid

    def _fresh(self) -> Tree:
        url = None if isinstance(self._target, Path) else self._target
        tree = walk(self.root(), url, partial(load, self._fetcher), self._scan)
        for note in tree.notes:
            self._log(note)
        return tree

    def _read(self, cid: str, url: str) -> Doc:
        doc = _own(load(self._fetcher, url), cid)
        self._index.put((cid, str(doc.get("id"))), url)
        return doc


def _own(doc: Doc, cid: str) -> Doc:
    doc.setdefault("collection", cid)
    return doc


def _guess(home: str | None, iid: str) -> tuple[str, ...]:
    name = quote(iid, safe="")
    return (urljoin(home, f"{name}/{name}.json"),) if home else ()
