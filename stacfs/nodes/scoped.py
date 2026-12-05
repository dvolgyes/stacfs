"""Query directories, filtered views, and result links at collection scope (§4.3, §5.6)."""

from errno import ENOENT
from functools import cache, partial

from stacfs.errors import StacError
from stacfs.nodes.cid import cid
from stacfs.nodes.folder import Folder
from stacfs.nodes.gather import gather
from stacfs.nodes.itemnames import itemnames
from stacfs.nodes.link import Link
from stacfs.nodes.links import links
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.pages import pages
from stacfs.nodes.resultfile import resultfile
from stacfs.nodes.resultfiles import resultfiles
from stacfs.paths.location import Location
from stacfs.paths.page_name import page_name
from stacfs.paths.reserved import NEXT, PAGES, RESULT_FILES
from stacfs.paths.target import target
from stacfs.query.bounds import Bounds
from stacfs.query.model import Query
from stacfs.results.resultset import ResultSet


def scoped(mount: Mount, location: Location, query: Query) -> Node:
    """Return the node of a path below a query segment, at collection scope.

    Items are symlinks to their canonical directories; page 1 is listed
    directly, later pages below ``@page/``.

    Args:
        mount: The mount state.
        location: A ``query``, ``view``, or ``link`` location with a collection.
        query: The effective filter of the query chain.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a name that does not exist; the failure of
            the result set for its result files and listings.
    """
    name, coll = location.parts[:2]
    source = mount.sources[name]
    found = cid(mount, source, coll)
    if found is None or source.backend.collection(found) is None:
        raise StacError(ENOENT, "")
    query &= Query(Bounds(collections=frozenset({found})))
    walk = mount.results.get(source.spec.name, source.backend, query)
    path, home = "/" + "/".join(location.raw), f"/{name}/{coll}"
    rest = location.rest
    if len(location.parts) == 3:
        return _member(
            mount, walk, location.parts[2], target(path, f"{home}/{location.parts[2]}")
        )
    if rest and rest[0] in RESULT_FILES:
        outcome = partial(gather, mount, [name], query, location.last.name)
        return resultfile(rest[0], outcome)
    if rest:
        return pages(mount, walk, rest, where=(path, home))
    files = list(RESULT_FILES) if location.kind == "query" else []
    shown = cache(lambda: _first(mount, walk))
    steps = {NEXT: Link(f"{PAGES}/{page_name(2)}"), PAGES: Folder(tuple)}
    return Folder(
        lambda: [*files, *shown()],
        writable=True,
        known=lambda: (
            (resultfiles(mount, [name], query, location) if files else {})
            | links(shown(), steps, where=(path, home))
        ),
    )


def _member(mount: Mount, walk: ResultSet, name: str, goal: str) -> Link:
    page = walk.page(1)
    if page is None or name not in itemnames(mount.names, page):
        raise StacError(ENOENT, "")
    return Link(goal)


def _first(mount: Mount, walk: ResultSet) -> list[str]:
    page = walk.page(1)
    if page is None:
        return [PAGES]
    more = [NEXT] if page.cursor is not None else []
    return [*itemnames(mount.names, page), *more, PAGES]
