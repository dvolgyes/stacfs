"""The page paths below a collection or a query directory (§5.6)."""

from stacfs.paths.page import page
from stacfs.paths.reserved import NEXT, PAGES
from stacfs.query.segment import Segment


def paged(rest: tuple[str, ...]) -> bool:
    """Return whether names below a collection form a valid page path.

    Valid: ``@next``, ``@page``, ``@page/{nnnn}``, and ``@page/{nnnn}/{item}``.
    """
    if rest in {(NEXT,), (PAGES,)}:
        return True
    if rest[0] != PAGES or page(rest[1]) is None:
        return False
    return len(rest) == 2 or (len(rest) == 3 and not Segment.match(rest[2]))
