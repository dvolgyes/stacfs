"""What a result set has reached so far (§5.1, §5.6)."""

from dataclasses import dataclass
from typing import Literal

from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.page import Page
from stacfs.results.failure import Failure

type State = Literal["pending", "ok", "partial", "error"]


@dataclass(frozen=True)
class Progress:
    """An immutable snapshot of a result set.

    :ivar pages: The reached pages, in order; later items keep only their IDs.
    :ivar more: Whether a page after the last reached page can exist.
    :ivar warnings: Why the result set ended early.
    :ivar failure: Why the last request failed, if it did.
    :ivar executed: When the first page arrived, in seconds since the epoch.
    :ivar seen: The cursors already requested, to detect a cycle.
    :ivar capped: Whether ``limit`` ended the walk before the server's items ended.
    """

    pages: tuple[Page, ...] = ()
    more: bool = True
    warnings: tuple[str, ...] = ()
    failure: Failure | None = None
    executed: float | None = None
    seen: frozenset[Cursor] = frozenset()
    capped: bool = False

    @property
    def state(self) -> State:
        """``error`` without pages after a failure, ``pending`` before the first page."""
        if not self.pages:
            return "pending" if self.failure is None else "error"
        return "partial" if self.warnings or self.failure else "ok"

    @property
    def items(self) -> tuple[Doc, ...]:
        """The items of every reached page, in order."""
        return tuple(doc for page in self.pages for doc in page.items)
