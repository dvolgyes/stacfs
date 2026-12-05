"""The result files of a query directory that need no request (§5.2, §11)."""

from collections.abc import Sequence

from stacfs.nodes.blob import Blob
from stacfs.nodes.gather import gather
from stacfs.nodes.mount import Mount
from stacfs.nodes.resultfile import resultfile
from stacfs.paths.location import Location
from stacfs.paths.reserved import RESULT_FILES
from stacfs.query.model import Query


def resultfiles(
    mount: Mount, names: Sequence[str], query: Query, location: Location
) -> dict[str, Blob]:
    """Return the result files that a lookup gives without a request.

    ``filter.json`` and ``status.json`` always, the written filter for a
    registered directory; the others once every result set has reached its
    result files and the query has not failed.

    Args:
        mount: The mount state.
        names: Provider directory names of the scope, in name order.
        query: The effective filter of the scope.
        location: The query directory.

    Returns:
        The files by name.
    """
    now = gather(mount, names, query, location.last.name, False)
    found = {n: resultfile(n, lambda _: now) for n in ("filter.json", "status.json")}
    mine = mount.queries.find(location.raw)
    if mine is not None and mine.data is not None:
        found["filter.json"] = Blob(mine.data, writable=True)
    sources = [mount.sources[n].spec.name for n in names]
    if now.state == "error" or not all(mount.results.ready(s, query) for s in sources):
        return found
    return {n: found.get(n) or resultfile(n, lambda _: now) for n in RESULT_FILES}
