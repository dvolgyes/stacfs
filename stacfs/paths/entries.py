"""Result files and page paths inside a query directory or a view (§5.5, §5.6)."""

from errno import ENOENT

from stacfs.errors import StacError
from stacfs.paths.location import Location
from stacfs.paths.paged import paged
from stacfs.paths.reserved import RESULT_FILES
from stacfs.query.segment import Segment


def entries(
    rest: tuple[str, ...],
    parts: tuple[str, ...],
    chain: tuple[Segment, ...],
    raw: tuple[str, ...],
) -> Location:
    """Return the location of a reserved entry below the scope ``parts``.

    A result file must be the last segment; page paths need collection scope.

    Args:
        rest: The segments from the reserved name to the end.
        parts: The object segments of the scope.
        chain: The query segments before ``rest``.
        raw: Every segment of the path.

    Returns:
        A ``query`` location directly below a query segment, else a ``view``.

    Raises:
        StacError: ``ENOENT`` for any other shape.
    """
    if rest[0] in RESULT_FILES:
        valid = len(rest) == 1
    else:
        valid = len(parts) == 2 and paged(rest)
    if not valid:
        raise StacError(ENOENT, "")
    kind = "query" if Segment.match(raw[-len(rest) - 1]) else "view"
    return Location(kind, parts, chain, rest, raw)
