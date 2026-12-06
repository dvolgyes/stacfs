"""The full items of result hits that came from slim pages (§5.4)."""

from collections.abc import Mapping, Sequence

from stacfs.backends.doc import Doc
from stacfs.backends.page import PAGE_SIZE
from stacfs.backends.protocol import Backend
from stacfs.invalid import Invalid
from stacfs.query.bounds import Bounds
from stacfs.query.model import Query
from stacfs.results.merge import Hit
from stacfs.results.slimmed import slimmed


def whole(
    backends: Mapping[str, Backend], query: Query, hits: Sequence[Hit]
) -> list[Doc]:
    """Return the items of ``hits`` in full, in order.

    The hits of a provider whose pages were slim are read again: one ``ids``
    search per collection and :data:`PAGE_SIZE` items, then one item read for
    each item that the search does not return. An item that neither returns
    stays as it is.

    Args:
        backends: Provider directory name to its source.
        query: The effective filter.
        hits: Provider directory name and item, in result order.

    Returns:
        The items.
    """
    wanted: dict[tuple[str, str], list[str]] = {}
    for provider, doc in hits:
        cid, iid = doc.get("collection"), doc.get("id")
        backend = backends.get(provider)
        if (
            backend is not None
            and isinstance(cid, str)
            and isinstance(iid, str)
            and slimmed(backend.capabilities(), query)
        ):
            wanted.setdefault((provider, cid), []).append(iid)
    found: dict[tuple[str, str, str], Doc] = {}
    for (provider, cid), ids in wanted.items():
        for iid, doc in _read(backends[provider], cid, ids).items():
            found[provider, cid, iid] = doc
    return [
        found.get((provider, str(doc.get("collection")), str(doc.get("id"))), doc)
        for provider, doc in hits
    ]


def _read(backend: Backend, cid: str, ids: list[str]) -> dict[str, Doc]:
    out: dict[str, Doc] = {}
    unique = list(dict.fromkeys(ids))
    for start in range(0, len(unique), PAGE_SIZE):
        chunk = frozenset(unique[start : start + PAGE_SIZE])
        bounds = Bounds(collections=frozenset({cid}), ids=chunk)
        page = backend.search(Query(bounds, limit=len(chunk)), None)
        for doc in () if isinstance(page, Invalid) else page.items:
            iid = doc.get("id")
            if doc.get("collection") == cid and isinstance(iid, str) and iid in chunk:
                out[iid] = doc
    for iid in unique:
        doc = out.get(iid) or backend.item(cid, iid)
        if doc is not None:
            out[iid] = doc
    return out
