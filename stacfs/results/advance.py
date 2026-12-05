"""One step of a result-set walk: adding the next page (§5.1, §5.6)."""

from dataclasses import replace

from stacfs.backends.doc import Doc
from stacfs.backends.page import Page
from stacfs.paths.reserved import MAX_PAGE
from stacfs.results.cut import Cut
from stacfs.results.progress import Progress

CYCLE = "a repeated next link ends the result set"
LAST = f"the page limit {MAX_PAGE} ends the result set; narrow the query"


def advance(progress: Progress, page: Page, cut: Cut, now: float) -> Progress:
    """Return the progress after ``page`` arrived as the next page.

    A page without items ends the walk and is kept only as page 1. ``limit``
    cuts the page and ends the walk. A repeated cursor, page 9999, and the
    page's notes end the walk with a warning.

    Args:
        progress: The progress before the page.
        page: The page that the last cursor returned.
        cut: The item bounds.
        now: The time, for the first page.

    Returns:
        The new progress.
    """
    number = len(progress.pages) + 1
    have = sum(len(p.items) for p in progress.pages)
    items = page.items if cut.limit is None else page.items[: cut.limit - have]
    if not items and number > 1:
        return replace(progress, more=False, failure=None)
    full = cut.limit is not None and have + len(items) >= cut.limit
    cursor = None if full or not items else page.cursor
    ends = [] if full else list(page.notes)
    if cursor is not None and cursor in progress.seen:
        cursor = None
        ends.append(CYCLE)
    elif cursor is not None and number == MAX_PAGE:
        cursor = None
        ends.append(LAST)
    kept = tuple(
        doc if have + index < cut.keep else _slim(doc)
        for index, doc in enumerate(items)
    )
    stored = replace(page, items=kept, cursor=cursor, notes=())
    return Progress(
        pages=(*progress.pages, stored),
        more=cursor is not None,
        warnings=(*progress.warnings, *ends),
        failure=None,
        executed=progress.executed if progress.executed is not None else now,
        seen=progress.seen if cursor is None else progress.seen | {cursor},
        capped=_capped(page, len(items), full=full),
    )


def _slim(doc: Doc) -> Doc:
    return {k: doc[k] for k in ("id", "collection") if k in doc}


def _capped(page: Page, kept: int, *, full: bool) -> bool:
    return full and (len(page.items) > kept or page.cursor is not None)
