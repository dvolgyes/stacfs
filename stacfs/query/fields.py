"""The item-search keys of a query and their validation (§6.3)."""

from collections.abc import Callable
from functools import partial
from types import MappingProxyType

from stacfs.invalid import Invalid
from stacfs.query.bounds import Bounds
from stacfs.query.box import Box
from stacfs.query.cql2 import cql2
from stacfs.query.extra import extra
from stacfs.query.limit import limit
from stacfs.query.model import Query
from stacfs.query.sortby import sortby
from stacfs.query.span import Span
from stacfs.query.strings import strings


def _build[T](
    parse: Callable[[object], T | Invalid], wrap: Callable[[T], Query], value: object
) -> Query | Invalid:
    result = parse(value)
    return result if isinstance(result, Invalid) else wrap(result)


_FIELDS: MappingProxyType[str, Callable[[object], Query | Invalid]] = MappingProxyType(
    {
        "bbox": partial(_build, Box.parse, lambda x: Query(Bounds(bbox=x))),
        "datetime": partial(_build, Span.parse, lambda x: Query(Bounds(span=x))),
        "collections": partial(_build, strings, lambda x: Query(Bounds(collections=x))),
        "ids": partial(_build, strings, lambda x: Query(Bounds(ids=x))),
        "sortby": partial(_build, sortby, lambda x: Query(sortby=x)),
        "limit": partial(_build, limit, lambda x: Query(limit=x)),
        "filter": partial(_build, cql2, lambda x: Query(cql2=x)),
        "intersects": partial(
            _build, partial(extra, "intersects"), lambda x: Query(extra=x)
        ),
        "query": partial(_build, partial(extra, "query"), lambda x: Query(extra=x)),
        "fields": partial(_build, partial(extra, "fields"), lambda x: Query(extra=x)),
    }
)
KEYS = frozenset(_FIELDS)


def field(key: str, value: object) -> Query | Invalid:
    """Validate the value of one of ``KEYS``, as a query.

    Args:
        key: An item-search key.
        value: Its decoded JSON value.

    Returns:
        The query with only this constraint, or why the value is invalid.
    """
    result = _FIELDS[key](value)
    if isinstance(result, Invalid):
        return Invalid(f"{key} {result.reason}")
    return result
