"""``@next`` and ``@page/`` below a directory that lists items (§5.6)."""

from errno import ENOENT

from stacfs.backends.page import Page
from stacfs.errors import StacError
from stacfs.nodes.folder import Folder
from stacfs.nodes.itemnames import itemnames
from stacfs.nodes.link import Link
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.paths.page import page
from stacfs.paths.page_name import page_name
from stacfs.paths.reserved import NEXT, PAGES, PREV
from stacfs.paths.target import target
from stacfs.results.resultset import ResultSet


def pages(
    mount: Mount,
    found: ResultSet,
    rest: tuple[str, ...],
    *,
    path: str,
    home: str,
) -> Node:
    """Return the page entry ``rest``.

    Args:
        mount: The mount state.
        found: The result set of the directory.
        rest: ``@next``, ``@page``, ``@page/{nnnn}``, or ``@page/{nnnn}/{name}``.
        path: The path of the entry, from a root that ``home`` shares.
        home: The canonical collection directory, from the same root.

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
        return Folder(lambda: [page_name(n) for n in range(1, found.listed(most) + 1)])
    number = page(rest[1]) or 0
    current = found.page(number)
    if current is None:
        raise StacError(ENOENT, "")
    names = itemnames(mount.names, current)
    steps = _steps(number, current)
    if len(rest) == 2:
        return Folder(lambda: [*names, *steps])
    return _entry(rest[2], names, steps, target(path, f"{home}/{rest[2]}"))


def _entry(name: str, names: list[str], steps: dict[str, str], goal: str) -> Link:
    if name in steps:
        return Link(steps[name])
    if name in names:
        return Link(goal)
    raise StacError(ENOENT, "")


def _steps(number: int, current: Page) -> dict[str, str]:
    more = {NEXT: f"../{page_name(number + 1)}"} if current.cursor is not None else {}
    back = {PREV: f"../{page_name(number - 1)}"} if number > 1 else {}
    return more | back
