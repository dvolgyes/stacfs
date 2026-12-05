"""``@next`` and ``@page/`` below a directory that lists items (§5.6)."""

from errno import ENOENT
from functools import cache

from stacfs.errors import StacError
from stacfs.nodes.folder import Folder
from stacfs.nodes.link import Link
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.pagedir import pagedir
from stacfs.paths.page import page
from stacfs.paths.page_name import page_name
from stacfs.paths.reserved import NEXT, PAGES
from stacfs.results.resultset import ResultSet


def pages(
    mount: Mount,
    found: ResultSet,
    rest: tuple[str, ...],
    *,
    where: tuple[str, str],
) -> Node:
    """Return the page entry ``rest``.

    Args:
        mount: The mount state.
        found: The result set of the directory.
        rest: ``@next``, ``@page``, ``@page/{nnnn}``, or ``@page/{nnnn}/{name}``.
        where: The path of the entry, and the canonical collection directory
            from the same root.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a page or name that does not exist; the
            failure of a request.
    """
    if rest == (NEXT,):
        first = found.page(1)
        if first is None or first.cursor is None:
            raise StacError(ENOENT, "")
        return Link(f"{PAGES}/{page_name(2)}")
    if rest == (PAGES,):
        most = mount.results.search.pages
        shown = cache(lambda: [page_name(n) for n in range(1, found.listed(most) + 1)])
        return Folder(
            lambda: list(shown()), known=lambda: dict.fromkeys(shown(), Folder(tuple))
        )
    return pagedir(mount, found, page(rest[1]) or 0, rest[2:], where=where)
