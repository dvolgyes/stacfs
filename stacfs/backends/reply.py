"""One page of a STAC API search reply (§5.1, §5.3)."""

from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.page import Matched, Page


def reply(doc: Doc, nxt: Cursor | str | None) -> Page:
    """Return the page of a FeatureCollection.

    ``numberMatched`` is an exact count and ``context.matched`` an estimate.
    The next cursor is kept only when the page has items; a reason not to
    follow the next link becomes a note.

    Args:
        doc: The normalized FeatureCollection.
        nxt: The next request, or why there is none.

    Returns:
        The page.
    """
    features = doc.get("features")
    items = (
        tuple(f for f in features if isinstance(f, dict))
        if isinstance(features, list)
        else ()
    )
    matched, kind = _count(doc)
    cursor = nxt if isinstance(nxt, Cursor) and items else None
    notes = (nxt,) if isinstance(nxt, str) else ()
    return Page(items, cursor, matched, kind, notes)


def _count(doc: Doc) -> tuple[int | None, Matched]:
    context = doc.get("context")
    found: tuple[tuple[object, Matched], ...] = (
        (doc.get("numberMatched"), "exact"),
        (context.get("matched") if isinstance(context, dict) else None, "estimate"),
    )
    for value, kind in found:
        if isinstance(value, int) and not isinstance(value, bool):
            return value, kind
    return None, "unknown"
