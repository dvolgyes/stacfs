"""Provider directories: ``{p}/`` (§3, §3.1, D33)."""

from errno import ENOENT

from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.collection import collection
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.rootfile import NAMES, rootfile
from stacfs.nodes.source import Source
from stacfs.providers.titles import naming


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
        return Folder(
            lambda: [
                *(n for n in NAMES if rootfile(source, n) is not None),
                *_names(mount, source),
            ],
            writable=True,
        )
    head = rest[0]
    if head in NAMES:
        data = rootfile(source, head)
        if len(rest) > 1 or data is None:
            raise StacError(ENOENT, "")
        return Blob(data)
    cid = _cid(mount, source, head)
    if cid is None:
        raise StacError(ENOENT, "")
    return collection(mount, source, (source.spec.name, head), cid, rest[1:])


def _names(mount: Mount, source: Source) -> list[str]:
    colls = source.backend.collections()
    if source.spec.titles:
        found = naming(colls, titles=True)
        for note in found.notes:
            mount.log.add(source.spec.name, note)
        return list(found.names.values())
    return [
        mount.names.name(c)
        for doc in colls
        if isinstance(c := doc.get("id"), str) and c
    ]


def _cid(mount: Mount, source: Source, name: str) -> str | None:
    if source.spec.titles:
        return naming(source.backend.collections(), titles=True).ids.get(name)
    return mount.names.decode(name)
