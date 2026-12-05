"""Arrange the members of a zip into a directory tree (§8.7, D34)."""

from stacfs.names.pattern import PLAIN
from stacfs.zips.contents import Contents
from stacfs.zips.layout import Layout
from stacfs.zips.member import Member

LOCAL = 30


def arrange(contents: Contents) -> Layout:
    """Return the tree of the members, each directory in zip order.

    A directory lists its entries in the order of their first member by
    local header offset. A member is not listed when a path component is
    not a plain name, when its data cannot lie before the central
    directory, or when its path is already a file or directory.

    Args:
        contents: The central directory.

    Returns:
        The tree.
    """
    dirs: dict[tuple[str, ...], dict[str, None]] = {(): {}}
    files: dict[tuple[str, ...], Member] = {}
    hidden = 0
    for member in sorted(contents.members, key=lambda m: m.offset):
        path = _path(member, contents.end)
        if path is None or not _place(path, member, dirs, files):
            hidden += 1
    return Layout({k: tuple(v) for k, v in dirs.items()}, files, hidden, contents.end)


def _path(member: Member, end: int) -> tuple[tuple[str, ...], bool] | None:
    folder = member.name.endswith("/")
    parts = tuple(member.name.removesuffix("/").split("/"))
    data = member.offset + LOCAL + len(member.raw) + member.data.packed
    fits = member.offset >= 0 and (folder or data <= end)
    plain = all(PLAIN.fullmatch(p) for p in parts)
    return (parts, folder) if fits and plain else None


def _place(
    path: tuple[tuple[str, ...], bool],
    member: Member,
    dirs: dict[tuple[str, ...], dict[str, None]],
    files: dict[tuple[str, ...], Member],
) -> bool:
    parts, folder = path
    above = any(parts[:i] in files for i in range(1, len(parts)))
    taken = parts in files or (not folder and parts in dirs)
    if above or taken:
        return False
    for i, name in enumerate(parts):
        dirs.setdefault(parts[:i], {})[name] = None
    if folder:
        dirs.setdefault(parts, {})
    else:
        files[parts] = member
    return True
