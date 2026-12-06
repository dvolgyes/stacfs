"""The result sets behind one query directory (§5.2, §5.5)."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from errno import EIO

from stacfs.backends.doc import Doc
from stacfs.backends.page import Matched
from stacfs.config.search import Search
from stacfs.errors import StacError
from stacfs.query.model import Query
from stacfs.results.merge import Hit, merge
from stacfs.results.progress import Progress, State


@dataclass(frozen=True)
class Outcome:
    """The snapshots of the providers below the scope of a query directory.

    :ivar query: The effective filter.
    :ivar name: The query label, or ``None``.
    :ivar parts: Provider name and snapshot, in provider-name order.
    :ivar keep: Most items in the result files.
    :ivar problem: Why the written filter is invalid; such a query sends nothing.
    :ivar columns: Item properties in ``results.tsv`` after the fixed columns.
    :ivar whole: Returns the full items of hits, for ``results.geojson``.
    """

    query: Query
    name: str | None
    parts: tuple[tuple[str, Progress], ...]
    keep: int
    problem: str | None = None
    columns: tuple[str, ...] = Search.columns
    whole: Callable[[Sequence[Hit]], list[Doc]] = lambda hits: [d for _, d in hits]

    @property
    def state(self) -> State:
        """The overall state.

        ``error`` for an invalid filter and when every provider failed,
        ``partial`` when some did.
        """
        if self.problem is not None:
            return "error"
        states = {p.state for _, p in self.parts}
        if not states or states == {"pending"}:
            return "pending"
        if states == {"error"}:
            return "error"
        return "ok" if states == {"ok"} else "partial"

    def hits(self) -> list[Hit]:
        """Return the items of the result files with their providers.

        Returns:
            Provider directory name and item, in result order.

        Raises:
            StacError: The failure of the result set when its state is ``error``.
        """
        if self.problem is not None:
            raise StacError(EIO, self.problem)
        if self.state == "error":
            failure = next(p.failure for _, p in self.parts if p.failure is not None)
            raise StacError(failure.code, failure.message)
        parts = [
            [(name, doc) for doc in p.items[: self.keep]] for name, p in self.parts
        ]
        return merge(parts, self.query.sortby)[: self.keep]

    def truncated(self) -> bool:
        """Whether the server has, or may have, items that the result files omit."""
        held = [len(p.items) for _, p in self.parts]
        if sum(min(n, self.keep) for n in held) > self.keep:
            return True
        return any(
            p.more or p.capped or len(p.items) > self.keep for _, p in self.parts
        )

    def matched(self) -> tuple[int | None, Matched]:
        """Return the matched count over all providers and how exact it is."""
        firsts = [p.pages[0] for _, p in self.parts if p.pages]
        counts = [page.matched for page in firsts]
        if not firsts or None in counts or len(firsts) < len(self.parts):
            return None, "unknown"
        total = sum(c for c in counts if c is not None)
        exact = all(page.kind == "exact" for page in firsts)
        return total, "exact" if exact else "estimate"
