"""The ``/collections/{coll}/items`` request for a server without item search (§14)."""

from urllib.parse import quote, urlencode

from stacfs.invalid import Invalid
from stacfs.query.model import Query


def items_url(query: Query, base: str, size: int) -> str | Invalid:
    """Return the URL of the first page of one collection's items.

    Only the collection, ``bbox``, ``datetime``, and ``limit`` can be sent.

    Args:
        query: The effective filter.
        base: The API URL without a trailing slash.
        size: The page size.

    Returns:
        The URL, or why this server cannot evaluate the query.
    """
    cids = query.bounds.collections
    if cids is None or len(cids) != 1:
        return Invalid("the server has no item search; give exactly one collection")
    if _other(query):
        return Invalid("the server has no item search; only bbox and datetime work")
    params: dict[str, str | int] = {"limit": min(size, query.limit or size)}
    if query.bounds.bbox is not None:
        params["bbox"] = ",".join(map(str, query.bounds.bbox.as_json()))
    if query.bounds.span is not None:
        params["datetime"] = query.bounds.span.text()
    (cid,) = cids
    return f"{base}/collections/{quote(cid, safe='')}/items?{urlencode(params)}"


def _other(query: Query) -> bool:
    return bool(
        query.filters or query.cql2 or query.sortby or query.extra or query.bounds.ids
    )
