"""The item-search body for a query, in the strongest form the server supports (§5.4)."""

import json
from types import MappingProxyType

from stacfs.backends.capabilities import Capabilities
from stacfs.backends.filter_body import filter_body
from stacfs.invalid import Invalid
from stacfs.query.model import Query

_NEEDS = MappingProxyType({"fields": "fields", "query": "query", "sortby": "sort"})


def search_body(
    query: Query, caps: Capabilities, size: int
) -> dict[str, object] | Invalid:
    """Return the POST ``/search`` body of the first page.

    Args:
        query: The effective filter.
        caps: The server's capabilities.
        size: The page size.

    Returns:
        The body, or why the server cannot evaluate the query.
    """
    if query.conflict:
        return Invalid(query.conflict)
    out = query.bounds.canonical()
    out["limit"] = min(size, query.limit or size)
    out.update((k, json.loads(v)) for k, v in query.extra)
    if query.sortby:
        out["sortby"] = [{"field": p, "direction": d} for p, d in query.sortby]
    missing = _missing(out, caps)
    if missing is not None:
        return Invalid(f"the server does not support {missing}")
    found = filter_body(query, caps)
    return found if isinstance(found, Invalid) else out | found


def _missing(body: dict[str, object], caps: Capabilities) -> str | None:
    return next(
        (k for k, cap in _NEEDS.items() if k in body and not getattr(caps, cap)), None
    )
