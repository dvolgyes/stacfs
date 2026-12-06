"""A lazily executed, single-flight result set (§5.1, §5.6, §15)."""

import threading
import time
from collections.abc import Callable
from dataclasses import replace
from errno import EIO

from stacfs.backends.cursor import Cursor
from stacfs.backends.page import PAGE_SIZE, Page
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.paths.reserved import MAX_PAGE
from stacfs.query.model import Query
from stacfs.results.advance import advance
from stacfs.results.cut import Cut
from stacfs.results.failure import Failure
from stacfs.results.progress import Progress

type Search = Callable[[Query, Cursor | None], Page | Invalid]


class ResultSet:
    """The pages of one query on one provider, reached forward through cursors.

    Readers take ``progress`` without a lock; one walk at a time replaces it,
    so concurrent readers never fetch a page twice.

    :ivar progress: The current snapshot.
    :ivar _search: Sends the search requests.
    :ivar _query: The effective filter.
    :ivar _cut: The item bounds.
    :ivar _walk: Most requests of one lookup (``max_page_walk``).
    :ivar _lock: Makes the walk single-flight.
    :ivar _clock: Seconds since the epoch.
    """

    progress: Progress
    _search: Search
    _query: Query
    _cut: Cut
    _walk: int
    _lock: threading.Lock
    _clock: Callable[[], float]

    def __init__(
        self,
        search: Search,
        query: Query,
        cut: Cut,
        *,
        walk: int,
        clock: Callable[[], float] = time.time,
    ) -> None:
        """Create a result set; no request is sent before the first lookup.

        Args:
            search: Sends the search requests.
            query: The effective filter.
            cut: The item bounds.
            walk: Most requests of one lookup.
            clock: Seconds since the epoch.
        """
        self.progress = Progress()
        self._search = search
        self._query = query
        self._cut = cut
        self._walk = walk
        self._lock = threading.Lock()
        self._clock = clock

    def head(self) -> Progress:
        """Reach the items of the result files, or the end; failures stay in the result."""
        self._reach(self._headed)
        return self.progress

    def ready(self) -> bool:
        """Whether :meth:`head` returns without a request."""
        return self._headed(self.progress) or not self.progress.more

    def page(self, number: int) -> Page | None:
        """Return the page ``number``, walking forward to it.

        Args:
            number: The page number, from 1.

        Returns:
            The page; ``None`` after the last page.

        Raises:
            StacError: The failure of a request; ``EIO`` when the page is more
                than ``max_page_walk`` requests away.
        """
        self._reach(lambda p: len(p.pages) >= number)
        found = self.progress
        if number <= len(found.pages):
            return found.pages[number - 1]
        if found.failure is not None:
            raise StacError(found.failure.code, found.failure.message)
        if not found.more:
            return None
        reached = len(found.pages)
        raise StacError(
            EIO,
            f"page {number} not reached: the walk stopped at page {reached} "
            f"after {self._walk} requests; use @next or a narrower query",
        )

    def ahead(self, number: int) -> None:
        """Walk forward to page ``number``; a failure stays in ``progress``."""
        self._reach(lambda p: len(p.pages) >= number)

    def listed(self, most: int) -> int:
        """Return how many page directories ``@page/`` lists (§5.6).

        With an exact count of at most ``most`` pages, every page up to the
        count is listed without a request; otherwise the reached pages and,
        when the last one has a cursor, the next one.

        Args:
            most: ``max_listed_pages``.

        Returns:
            The number of listed pages; the failure of the first request raises.
        """
        first = self.page(1)
        if first is None:
            return 0
        if first.kind == "exact" and first.matched is not None:
            limit = self._cut.limit
            total = first.matched if limit is None else min(first.matched, limit)
            capped = first.cursor is not None and 0 < len(first.items) < PAGE_SIZE
            size = len(first.items) if capped else PAGE_SIZE
            count = max(1, -(-total // size))
            if count <= most:
                return count
        found = self.progress
        return min(len(found.pages) + int(found.more), MAX_PAGE)

    def _headed(self, found: Progress) -> bool:
        return sum(len(x.items) for x in found.pages) >= self._cut.keep

    def _reach(self, done: Callable[[Progress], bool]) -> None:
        if done(self.progress) or not self.progress.more:
            return
        with self._lock:
            for _ in range(self._walk):
                current = self.progress
                if done(current) or not current.more:
                    return
                self.progress = self._step(current)
                if self.progress.failure is not None:
                    return

    def _step(self, current: Progress) -> Progress:
        if self._query.empty:
            return advance(
                current, Page((), None, 0, "exact"), self._cut, self._clock()
            )
        if self._query.conflict is not None:
            return replace(
                current, more=False, failure=Failure(EIO, self._query.conflict)
            )
        cursor = current.pages[-1].cursor if current.pages else None
        try:
            found = self._search(self._query, cursor)
        except StacError as error:
            return replace(
                current, failure=Failure(error.code, error.message, error.status)
            )
        if isinstance(found, Invalid):
            return replace(current, more=False, failure=Failure(EIO, found.reason))
        return advance(current, found, self._cut, self._clock())
