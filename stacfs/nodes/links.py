"""The entries of a directory that lists items as symlinks (§4.3, §5.6)."""

from collections.abc import Iterable, Mapping

from stacfs.nodes.folder import Child
from stacfs.nodes.link import Link
from stacfs.paths.target import target


def links(
    names: Iterable[str], steps: Mapping[str, Child], *, where: tuple[str, str]
) -> dict[str, Child]:
    """Return the node of each name: its step, else the symlink to its item.

    Args:
        names: The entry names, in listing order.
        steps: The nodes of the entries that are no item.
        where: The directory path, and the canonical collection directory.

    Returns:
        The nodes, in listing order.
    """
    path, home = where
    return {
        n: steps[n] if n in steps else Link(target(f"{path}/{n}", f"{home}/{n}"))
        for n in names
    }
