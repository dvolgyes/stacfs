"""Query directories and filtered views at root and provider scope (§4.1, §6.5)."""

from functools import cache, partial

from stacfs.nodes.dirnames import dirnames
from stacfs.nodes.effective import effective
from stacfs.nodes.folder import Folder
from stacfs.nodes.gather import gather
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.resultfile import resultfile
from stacfs.nodes.resultfiles import resultfiles
from stacfs.nodes.scoped import scoped
from stacfs.nodes.written import written
from stacfs.paths.location import Location
from stacfs.paths.reserved import RESULT_FILES
from stacfs.query.model import Query
from stacfs.query.overlaps import overlaps


def filtered(mount: Mount, location: Location) -> Node:
    """Return the node of a path below a query segment.

    Args:
        mount: The mount state.
        location: A ``query``, ``view``, or ``link`` location.

    Returns:
        The node; a name that does not exist raises ``ENOENT``, and the
        result files and listings raise the failure of their result set.
        Written-form segments take their committed filters (§6.3).
    """
    filled = written(mount, location)
    if not isinstance(filled, Location):
        return filled
    location = filled
    query = effective(location.chain)
    if len(location.parts) > 1:
        return scoped(mount, location, query)
    names = list(location.parts) or sorted(mount.sources)
    if location.rest:
        outcome = partial(gather, mount, names, query, location.last.name)
        return resultfile(location.rest[0], outcome)
    files = list(RESULT_FILES) if location.kind == "query" else []
    sent = cache(lambda: resultfiles(mount, names, query, location) if files else {})
    shown = (
        cache(lambda: list(mount.sources))
        if not location.parts
        else cache(lambda: _collections(mount, names[0], query))
    )
    return Folder(
        lambda: [*files, *shown()],
        writable=True,
        known=lambda: sent() | {n: Folder(tuple, writable=True) for n in shown()},
    )


def _collections(mount: Mount, name: str, query: Query) -> list[str]:
    source = mount.sources[name]
    shown = dirnames(mount, source)
    return [
        shown[c]
        for doc in source.backend.collections()
        if isinstance(c := doc.get("id"), str) and c in shown and overlaps(query, doc)
    ]
