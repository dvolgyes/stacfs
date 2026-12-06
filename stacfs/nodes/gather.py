"""The result sets behind a query directory, over its providers (§5.1, §5.5)."""

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from functools import partial

from stacfs.nodes.mount import Mount
from stacfs.query.model import Query
from stacfs.results.outcome import Outcome
from stacfs.results.progress import Progress
from stacfs.results.resultset import ResultSet
from stacfs.results.whole import whole

_WORKERS = 8


def gather(
    mount: Mount,
    names: Sequence[str],
    query: Query,
    label: str | None,
    run: bool,
) -> Outcome:
    """Return the snapshots of ``query`` on the providers ``names``.

    Args:
        mount: The mount state.
        names: Provider directory names, in name order.
        query: The effective filter of the scope.
        label: The query name, for ``status.json``.
        run: Whether to execute the result sets, in parallel; without it,
            nothing is sent and an unknown result set is pending.

    Returns:
        The snapshots.
    """
    results = mount.results
    if run:
        sources = [mount.sources[n] for n in names]
        sets = [results.get(s.spec.name, s.backend, query) for s in sources]
        with ThreadPoolExecutor(max_workers=min(len(sets), _WORKERS) or 1) as pool:
            found = list(pool.map(ResultSet.head, sets))
    else:
        known = [results.find(mount.sources[n].spec.name, query) for n in names]
        found = [Progress() if s is None else s.progress for s in known]
    return Outcome(
        query,
        label,
        tuple(zip(names, found, strict=True)),
        results.keep(query),
        columns=results.search.columns,
        whole=partial(whole, {n: mount.sources[n].backend for n in names}, query),
    )
