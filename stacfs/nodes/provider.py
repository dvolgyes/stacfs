"""Provider directories: ``{p}/`` (§3, §3.1, D33)."""

from errno import ENOENT
from functools import cache

from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.cid import cid
from stacfs.nodes.collection import collection
from stacfs.nodes.dirnames import dirnames
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.queryables import NAME, queryables
from stacfs.nodes.rootfile import NAMES, rootfile
from stacfs.nodes.source import Source
from stacfs.paths.reserved import STATUS

FIXED = frozenset({*NAMES, NAME, STATUS})


def provider(mount: Mount, name: str, rest: tuple[str, ...]) -> Node:
    """Return the provider directory, or the node at ``rest`` below it.

    Args:
        mount: The mount state.
        name: The provider directory name.
        rest: The names below the provider directory.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a name that does not exist.
    """
    source = mount.sources[name]
    if not rest:
        return _listing(mount, name, source)
    head = rest[0]
    if head == STATUS:
        if len(rest) > 1:
            raise StacError(ENOENT, "")
        return Blob(mount.log.status(name))
    if head == NAME:
        return queryables(source, None, rest[1:])
    if head in NAMES:
        data = rootfile(source, head)
        if len(rest) > 1 or data is None:
            raise StacError(ENOENT, "")
        return Blob(data)
    found = cid(mount, source, head)
    if found is None:
        raise StacError(ENOENT, "")
    return collection(mount, source, (source.spec.name, head), found, rest[1:])


def _listing(mount: Mount, name: str, source: Source) -> Folder:
    colls = cache(
        lambda: [n for n in dirnames(mount, source).values() if n not in FIXED]
    )
    files = cache(
        lambda: {n: d for n in NAMES if (d := rootfile(source, n)) is not None}
    )
    return Folder(
        lambda: [
            *files(),
            STATUS,
            *([NAME] if source.backend.capabilities().filter else []),
            *colls(),
        ],
        writable=True,
        known=lambda: {
            **{n: Blob(d) for n, d in files().items()},
            STATUS: Blob(mount.log.status(name)),
            **{n: Folder(tuple, writable=True) for n in colls()},
        },
    )
