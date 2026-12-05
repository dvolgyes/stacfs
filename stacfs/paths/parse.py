"""Parsing of a mount path into a ``Location`` (§4.1)."""

from errno import ENOENT

from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.paths.canonical import canonical
from stacfs.paths.entries import entries
from stacfs.paths.location import Location
from stacfs.paths.reserved import NEXT, PAGES, RESULT_FILES
from stacfs.query.segment import Segment


def parse(path: str, providers: frozenset[str]) -> Location:
    """Parse a mount path.

    Query segments are allowed after the root, a provider, a collection, and
    another query segment; reserved names win over catalog names.

    Args:
        path: An absolute path inside the mount.
        providers: The names of the enabled providers.

    Returns:
        What the path names.

    Raises:
        StacError: ``ENOENT``; a malformed query segment gives its reason.
    """
    raw = tuple(s for s in path.split("/") if s)
    if not any(map(Segment.match, raw)):
        if not canonical(raw, providers):
            raise StacError(ENOENT, "")
        return Location("object", raw, raw=raw)
    parts: list[str] = []
    chain: list[Segment] = []
    for index, text in enumerate(raw):
        if Segment.match(text):
            chain.append(_segment(text))
        elif chain and _reserved(text, len(parts), raw[index - 1]):
            return entries(raw[index:], tuple(parts), tuple(chain), raw)
        elif len(parts) == 2:
            if index != len(raw) - 1:
                raise StacError(ENOENT, "")
            return Location("link", (*parts, text), tuple(chain), raw=raw)
        elif not parts and text not in providers:
            raise StacError(ENOENT, "")
        else:
            parts.append(text)
    kind = "query" if Segment.match(raw[-1]) else "view"
    return Location(kind, tuple(parts), tuple(chain), raw=raw)


def _segment(text: str) -> Segment:
    parsed = Segment.parse(text)
    if isinstance(parsed, Invalid):
        raise StacError(ENOENT, parsed.reason)
    return parsed


def _reserved(text: str, depth: int, previous: str) -> bool:
    if Segment.match(previous) and text in RESULT_FILES:
        return True
    return depth == 2 and text in {NEXT, PAGES}
