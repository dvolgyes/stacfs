"""One page directory ``@page/{nnnn}/`` and its entries (§5.6)."""

from errno import ENOENT
from functools import cache

from stacfs.backends.page import Page
from stacfs.errors import StacError
from stacfs.nodes.folder import Child, Folder
from stacfs.nodes.itemnames import itemnames
from stacfs.nodes.link import Link
from stacfs.nodes.links import links
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.paths.page_name import page_name
from stacfs.paths.reserved import NEXT, PREV
from stacfs.paths.target import target
from stacfs.results.resultset import ResultSet


def pagedir(
    mount: Mount,
    found: ResultSet,
    number: int,
    rest: tuple[str, ...],
    *,
    where: tuple[str, str],
) -> Node:
    """Return page ``number``, or the entry ``rest[0]`` in it.

    A page that ``@page/`` lists resolves without a request, so a ``stat``
    of every listed page does not walk the result set; its listing fetches it.

    Args:
        mount: The mount state.
        found: The result set of the paged directory.
        number: The page number; ``0`` for a name that is no page.
        rest: Empty for the page directory, or one name in it.
        where: The path of the page directory or of the entry, and the
            canonical collection directory from the same root.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a page or name that does not exist; the
            failure of a request.
    """
    most = mount.results.search.pages
    if not rest and 0 < number <= found.listed(most):
        return _folder(mount, found, number, where)
    current = mount.results.page(found, number) if number else None
    if current is None:
        raise StacError(ENOENT, "")
    if not rest:
        return _folder(mount, found, number, where)
    steps = _steps(number, current)
    if rest[0] in steps:
        return Link(steps[rest[0]])
    if rest[0] in itemnames(mount.names, current):
        path, home = where
        return Link(target(path, f"{home}/{rest[0]}"))
    raise StacError(ENOENT, "")


def _folder(
    mount: Mount, found: ResultSet, number: int, where: tuple[str, str]
) -> Folder:
    @cache
    def entries() -> dict[str, Child]:
        """Return the item links and the steps of the page."""
        current = mount.results.page(found, number)
        if current is None:
            raise StacError(ENOENT, "")
        steps = {k: Link(v) for k, v in _steps(number, current).items()}
        names = [*itemnames(mount.names, current), *steps]
        return links(names, steps, where=where)

    return Folder(lambda: list(entries()), known=entries)


def _steps(number: int, current: Page) -> dict[str, str]:
    more = {NEXT: f"../{page_name(number + 1)}"} if current.cursor is not None else {}
    back = {PREV: f"../{page_name(number - 1)}"} if number > 1 else {}
    return more | back
