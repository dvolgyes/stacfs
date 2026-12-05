"""Commits of a written ``filter.json`` and the kernel caches they make stale (§6.3, §11)."""

from collections.abc import Callable

from stacfs.paths.reserved import RESULT_FILES
from stacfs.search.queries import Dir, Queries

FILTER = RESULT_FILES[0]


def commit(
    queries: Queries,
    where: Dir,
    data: bytes | None,
    invalidate: Callable[[str], object],
) -> None:
    """Store the filter bytes of ``where``, then drop what the kernel holds of it.

    The effective filter of a directory includes those of its enclosing
    directories (§6.5), so the files of every registered directory at or
    below ``where`` can change. The written ``filter.json`` itself is left
    out: its request is running, and the kernel updates its size itself.

    Args:
        queries: The registry.
        where: The raw path segments of the directory.
        data: The written bytes; ``None`` clears them.
        invalidate: Drops the kernel's attributes and pages of a mount path.
    """
    queries.commit(where, data)
    written = (*where, FILTER)
    stale = [
        path
        for folder in queries.below(where)
        for path in (folder, *((*folder, name) for name in RESULT_FILES))
        if path != written
    ]
    for path in stale:
        invalidate("/" + "/".join(path))
