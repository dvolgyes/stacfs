"""The path form of a query expression: ``key=value`` pairs joined by ``&`` (§6.2)."""

from urllib.parse import unquote

from stacfs.invalid import Invalid
from stacfs.query.fields import field
from stacfs.query.filter import Filter
from stacfs.query.model import Query
from stacfs.query.scalar import scalar

_KEYS = frozenset(
    {"bbox", "datetime", "collections", "ids", "sortby", "limit", "filter"}
)
_SINGLE = ("bbox", "datetime", "limit", "sortby")


def expression(expr: str) -> Query | Invalid:
    """Parse ``key=value&...``; each pair adds a constraint with AND.

    The keys are the item-search keys without object values, and property
    comparisons ``{prop}@{op}``. Values are percent-encoded; list items are
    comma-separated and decoded one by one.
    """
    texts = expr.split("&")
    keys = [unquote(t.partition("=")[0]) for t in texts]
    repeated = next((k for k in _SINGLE if keys.count(k) > 1), None)
    if repeated is not None:
        return Invalid(f"query key {repeated!r} repeated in one segment")
    result = Query()
    for text, key in zip(texts, keys, strict=True):
        _, sep, raw = text.partition("=")
        if not sep or not key:
            return Invalid(f"query constraint {text!r} is not key=value")
        part = field(key, _value(key, raw)) if key in _KEYS else _filter(key, raw)
        if isinstance(part, Invalid):
            return part
        result &= part
    return result


def _value(key: str, raw: str) -> object:
    items = [unquote(x) for x in raw.split(",")]
    text = unquote(raw)
    match key:
        case "bbox":
            return [scalar(x) for x in items]
        case "collections" | "ids":
            return items
        case "sortby":
            return [
                {
                    "field": x[1:] if x[:1] in {"+", "-"} else x,
                    "direction": "desc" if x.startswith("-") else "asc",
                }
                for x in items
            ]
        case "datetime":
            start, sep, end = text.partition("..")
            return f"{start}/{end}" if sep else text
        case "limit":
            return int(text) if text.isascii() and text.isdigit() else text
    return text


def _filter(key: str, raw: str) -> Query | Invalid:
    parsed = Filter.parse(key, raw)
    return parsed if isinstance(parsed, Invalid) else Query(filters=(parsed,))
