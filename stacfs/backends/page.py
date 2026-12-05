"""One page of a search: one server response or one static slice (§5.6)."""

from dataclasses import dataclass
from typing import Literal

from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc

PAGE_SIZE = 100

type Matched = Literal["exact", "estimate", "unknown"]


@dataclass(frozen=True)
class Page:
    """The items of one page and the way to the next.

    :ivar items: The normalized items, in server order.
    :ivar cursor: The next page, or ``None`` at the end.
    :ivar matched: The count of all matching items, when known.
    :ivar kind: How exact ``matched`` is (§5.3).
    :ivar notes: Why the result set ends early or is incomplete.
    """

    items: tuple[Doc, ...]
    cursor: Cursor | None = None
    matched: int | None = None
    kind: Matched = "unknown"
    notes: tuple[str, ...] = ()
