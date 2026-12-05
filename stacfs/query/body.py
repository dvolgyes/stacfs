"""The written form of a query: a ``filter.json`` item-search body (§6.3)."""

from stacfs.invalid import Invalid
from stacfs.query.fields import KEYS, field
from stacfs.query.model import Query
from stacfs.strict import loads


def body(data: bytes) -> Query | Invalid:
    """Parse a STAC item-search body.

    ``filter-lang`` is optional; when present, it must match the type of
    ``filter``.
    """
    try:
        doc = loads(data)
    except ValueError as exc:
        return Invalid(f"filter.json is not JSON: {exc}")
    if not isinstance(doc, dict):
        return Invalid("filter.json must hold a JSON object")
    unknown = sorted(set(doc) - KEYS - {"filter-lang"})
    if unknown:
        return Invalid(f"unknown item-search keys: {', '.join(unknown)}")
    lang = "cql2-text" if isinstance(doc.get("filter"), str) else "cql2-json"
    if doc.get("filter-lang", lang) != lang:
        return Invalid("filter-lang does not match the type of filter")
    result = Query()
    for key in sorted(set(doc) - {"filter-lang"}):
        part = field(key, doc[key])
        if isinstance(part, Invalid):
            return part
        result &= part
    return result
