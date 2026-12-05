"""The filter members of an item-search body (§5.4)."""

from types import MappingProxyType

from stacfs.backends.capabilities import Capabilities
from stacfs.invalid import Invalid
from stacfs.query.model import Query

_OPS = MappingProxyType(
    {
        "eq": "eq",
        "ne": "neq",
        "lt": "lt",
        "le": "lte",
        "gt": "gt",
        "ge": "gte",
        "in": "in",
    }
)


def filter_body(query: Query, caps: Capabilities) -> dict[str, object] | Invalid:
    """Return the filter members: CQL2, else the ``query`` extension.

    CQL2 goes as JSON unless a written filter is CQL2 text. The ``query``
    extension carries only path-form filters, and only when the query has no
    ``query`` member of its own.

    Args:
        query: The effective filter.
        caps: The server's capabilities.

    Returns:
        The members to add to the body, or why the server cannot evaluate them.
    """
    if not query.filters and not query.cql2:
        return {}
    if caps.filter:
        return _cql2(query)
    if caps.query and not query.cql2 and all(k != "query" for k, _ in query.extra):
        terms: dict[str, dict[str, object]] = {}
        for f in query.filters:
            terms.setdefault(f.prop, {})[_OPS[f.op]] = f.json()
        return {"query": terms}
    return Invalid("the server cannot evaluate this filter")


def _cql2(query: Query) -> dict[str, object] | Invalid:
    if not query.cql2:
        trees = [f.tree() for f in query.filters]
        tree = trees[0] if len(trees) == 1 else {"op": "and", "args": trees}
        return {"filter-lang": "cql2-json", "filter": tree}
    tree, text = query.cql2_json(), query.cql2_text()
    if tree is not None:
        return {"filter-lang": "cql2-json", "filter": tree}
    if text is not None:
        return {"filter-lang": "cql2-text", "filter": text}
    return Invalid("CQL2 text and CQL2 JSON cannot be combined")
