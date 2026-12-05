"""Whether a collection can hold items of a query (§6.5, D28)."""

from stacfs.backends.doc import Doc
from stacfs.query.box import Box
from stacfs.query.model import Query
from stacfs.query.span import Span


def overlaps(query: Query, doc: Doc) -> bool:
    """Return whether a collection passes ``collections``, ``bbox``, and ``datetime``.

    A collection without a valid extent passes. Property filters, ``ids``, and
    CQL2 do not hide collections.

    Args:
        query: The effective filter.
        doc: The collection.

    Returns:
        Whether a filtered view lists the collection.
    """
    bounds = query.bounds
    if bounds.collections is not None and doc.get("id") not in bounds.collections:
        return False
    extent = doc.get("extent")
    found = extent if isinstance(extent, dict) else {}
    box = Box.parse(_first(found.get("spatial"), "bbox"))
    if bounds.bbox is not None and isinstance(box, Box) and (box & bounds.bbox).empty:
        return False
    span = _span(_first(found.get("temporal"), "interval"))
    return bounds.span is None or span is None or not (span & bounds.span).empty


def _first(part: object, key: str) -> object:
    values = part.get(key) if isinstance(part, dict) else None
    return values[0] if isinstance(values, list) and values else None


def _span(pair: object) -> Span | None:
    if not isinstance(pair, list) or len(pair) != 2:
        return None
    ends = [v if isinstance(v, str) else ".." for v in pair]
    found = Span.parse("/".join(ends))
    return found if isinstance(found, Span) else None
