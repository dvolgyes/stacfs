"""The effective filter of a query chain (§6.5)."""

from errno import ENOENT

from stacfs.errors import StacError
from stacfs.query.model import Query
from stacfs.query.segment import Segment

_TWICE = "sortby given twice"


def effective(chain: tuple[Segment, ...]) -> Query:
    """Return the AND of the query segments, outermost first.

    Args:
        chain: The query segments of a path.

    Returns:
        The effective filter.

    Raises:
        StacError: ``ENOENT`` for a second ``sortby`` and for a written-form
            segment, which has no filter yet.
    """
    query = Query()
    for segment in chain:
        if segment.query is None:
            raise StacError(ENOENT, "")
        query &= segment.query
    if _TWICE in query.conflicts:
        raise StacError(ENOENT, f"{_TWICE} on the path")
    return query
