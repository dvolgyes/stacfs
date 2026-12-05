"""Provider directories: ``{p}/`` (§3, §3.1, D33)."""

from errno import ENOENT
from functools import cache, partial

from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.cid import cid
from stacfs.nodes.collection import collection
from stacfs.nodes.dirnames import dirnames
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.rootfile import NAMES, rootfile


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
        shown = cache(partial(dirnames, mount, source))
        files = cache(
            lambda: {n: d for n in NAMES if (d := rootfile(source, n)) is not None}
        )
        return Folder(
            lambda: [*files(), *shown().values()],
            writable=True,
            known=lambda: {
                **{n: Blob(d) for n, d in files().items()},
                **{n: Folder(tuple, writable=True) for n in shown().values()},
            },
        )
    head = rest[0]
    if head in NAMES:
        data = rootfile(source, head)
        if len(rest) > 1 or data is None:
            raise StacError(ENOENT, "")
        return Blob(data)
    found = cid(mount, source, head)
    if found is None:
        raise StacError(ENOENT, "")
    return collection(mount, source, (source.spec.name, head), found, rest[1:])
