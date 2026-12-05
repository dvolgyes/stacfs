"""The committed filters of written-form query segments on a path (§6.3)."""

from dataclasses import replace
from errno import ENOENT

from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.paths.location import Location
from stacfs.query.body import body
from stacfs.query.model import Query
from stacfs.query.segment import Segment
from stacfs.results.outcome import Outcome
from stacfs.results.status import status
from stacfs.search.written import Written


def written(mount: Mount, location: Location) -> Location | Node:
    """Give the written-form segments of ``location`` their committed filters.

    Args:
        mount: The mount state.
        location: A location below at least one query segment.

    Returns:
        The location with every filter in place; or the node, when the path
        names the ``filter.json`` of a written-form directory, a written-form
        directory without a valid filter, or an entry in such a directory.

    Raises:
        StacError: ``ENOENT`` for a written-form directory that is not
            registered, and for a path below one without a valid filter.
    """
    chain = list(location.chain)
    marks = [i for i, s in enumerate(location.raw) if Segment.match(s)]
    for n, index in enumerate(marks[: len(chain)]):
        if chain[n].query is not None:
            continue
        found = mount.queries.find(location.raw[: index + 1])
        if found is None:
            raise StacError(ENOENT, "")
        after = location.raw[index + 1 :]
        if found.data is not None and after == ("filter.json",):
            return Blob(found.data, writable=True)
        query = None if found.data is None else body(found.data)
        if not isinstance(query, Query):
            return _unready(chain[n].name, found, query, after)
        chain[n] = replace(chain[n], query=query)
    return replace(location, chain=tuple(chain))


def _unready(
    name: str | None, found: Written, invalid: Invalid | None, after: tuple[str, ...]
) -> Node:
    problem = None if invalid is None else invalid.reason
    report = Blob(status(Outcome(Query(), name, (), 0, problem)))
    if not after:
        files = {"status.json": report}
        if found.data is not None:
            files = {"filter.json": Blob(found.data, writable=True)} | files
        return Folder(lambda: list(files), known=lambda: files)
    if after != ("status.json",):
        raise StacError(ENOENT, "")
    return report
