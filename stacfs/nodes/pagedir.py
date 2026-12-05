"""One page directory ``@page/{nnnn}/`` and its entries (§5.6)."""

from errno import ENOENT

from stacfs.backends.page import Page
from stacfs.errors import StacError
from stacfs.nodes.folder import Folder
from stacfs.nodes.itemnames import itemnames
from stacfs.nodes.link import Link
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.paths.page_name import page_name
from stacfs.paths.reserved import NEXT, PREV
from stacfs.results.resultset import ResultSet


def pagedir(
    mount: Mount,
    found: ResultSet,
    number: int,
    rest: tuple[str, ...],
    *,
    goal: str,
) -> Node:
    """Return page ``number``, or the entry ``rest[0]`` in it.

    A page that ``@page/`` lists resolves without a request, so a ``stat``
    of every listed page does not walk the result set; its listing fetches it.

    Args:
        mount: The mount state.
        found: The result set of the paged directory.
        number: The page number; ``0`` for a name that is no page.
        rest: Empty for the page directory, or one name in it.
        goal: The target of the item symlink ``rest[0]``.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a page or name that does not exist; the
            failure of a request.
    """
    most = mount.results.search.pages
    if not rest and 0 < number <= found.listed(most):
        return Folder(lambda: _names(mount, found, number))
    current = found.page(number) if number else None
    if current is None:
        raise StacError(ENOENT, "")
    if not rest:
        return Folder(lambda: _names(mount, found, number))
    steps = _steps(number, current)
    if rest[0] in steps:
        return Link(steps[rest[0]])
    if rest[0] in itemnames(mount.names, current):
        return Link(goal)
    raise StacError(ENOENT, "")


def _names(mount: Mount, found: ResultSet, number: int) -> list[str]:
    current = found.page(number)
    if current is None:
        raise StacError(ENOENT, "")
    return [*itemnames(mount.names, current), *_steps(number, current)]


def _steps(number: int, current: Page) -> dict[str, str]:
    more = {NEXT: f"../{page_name(number + 1)}"} if current.cursor is not None else {}
    back = {PREV: f"../{page_name(number - 1)}"} if number > 1 else {}
    return more | back
