"""The result sets of a mount, by provider and query (§5.1)."""

import time
from collections.abc import Callable
from functools import partial

from stacfs.backends.protocol import Backend
from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.config.search import Search
from stacfs.query.model import Query
from stacfs.results.cut import Cut
from stacfs.results.resultset import ResultSet
from stacfs.results.slim import slim


class Results:
    """Result sets that live ``result_ttl_seconds`` after their last access.

    A root-scope query uses the provider-scope result set of each provider.

    :ivar search: The search limits.
    :ivar _sets: ``(provider, query key)`` to its result set.
    """

    search: Search
    _sets: Memo[tuple[str, str], ResultSet]

    def __init__(
        self,
        search: Search,
        *,
        ttl: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create an empty registry.

        Args:
            search: The search limits; ``max_query_dirs`` also bounds the result sets.
            ttl: Seconds a result set lives without access.
            clock: Monotonic seconds, for ``ttl``.
        """
        self.search = search
        self._sets = Memo(Bound(ttl=ttl, items=search.dirs, sliding=True), clock=clock)

    def get(self, provider: str, backend: Backend, query: Query) -> ResultSet:
        """Return the result set of ``query`` on ``provider``, made on first use."""
        return self._sets.get(
            (provider, query.key()), lambda: self._make(backend, query)
        )

    def find(self, provider: str, query: Query) -> ResultSet | None:
        """Return the result set when it exists; nothing is made or sent."""
        found = self._sets.find((provider, query.key()))
        return None if found is None else found[0]

    def ready(self, provider: str, query: Query) -> bool:
        """Return whether the result set exists and has reached its result files."""
        found = self.find(provider, query)
        return found is not None and found.ready()

    def keep(self, query: Query) -> int:
        """Return the number of items in the result files of ``query`` (§5.1)."""
        return min(query.limit or self.search.limit, self.search.items)

    def _make(self, backend: Backend, query: Query) -> ResultSet:
        cut = Cut(self.keep(query), query.limit)
        search = partial(slim, backend, self.search.columns)
        return ResultSet(search, query, cut, walk=self.search.walk)
