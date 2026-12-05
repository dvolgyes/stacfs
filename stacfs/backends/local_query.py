"""What a static catalog can evaluate without a server (§5.4)."""

from stacfs.invalid import Invalid
from stacfs.query.model import Query

_ONLY = "a static catalog evaluates only collections and ids"


def local_query(query: Query) -> Invalid | None:
    """Return why ``query`` cannot be evaluated locally, or ``None`` when it can."""
    if query.conflict:
        return Invalid(query.conflict)
    bounds = query.bounds
    rest = (query.filters, query.cql2, query.sortby, query.extra)
    if any(rest) or bounds.bbox is not None or bounds.span is not None:
        return Invalid(_ONLY)
    return None
