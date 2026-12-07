"""Asset directories: ``assets/{key}/`` of a collection or an item (§3, §8)."""

from collections.abc import Iterable, Mapping
from errno import ENOENT

from stacfs.assets.cog import note
from stacfs.assets.mime import extension
from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.fetched import fetched
from stacfs.nodes.folder import Child, Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.nodes.ready import ready
from stacfs.nodes.source import Source
from stacfs.project.levels import LEVELS

LEVEL = LEVELS["asset"]


def asset(
    mount: Mount,
    source: Source,
    doc: Mapping[str, object],
    rest: tuple[str, ...],
    *,
    siblings: Iterable[Mapping[str, object]] = (),
) -> Node:
    """Return the asset directory, or the entry ``rest[0]`` in it.

    Args:
        mount: The mount state.
        source: The provider of the asset.
        doc: The asset object.
        rest: Empty for the directory, else one entry name.
        siblings: The other assets of the object; a size that needs a
            request measures them too.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a name that does not exist.
    """
    data = f"data.{extension(doc.get('href'), doc.get('type'))}"
    meta = source.projections.files(doc, LEVEL, mount.names, taken=frozenset({data}))
    if not rest:
        return Folder(
            lambda: [*meta, "size", "access", data],
            known=lambda: _known(mount, source, doc, meta, data),
        )
    if len(rest) > 1:
        raise StacError(ENOENT, "")
    name = rest[0]
    if name in meta:
        return Blob(meta[name])
    if name not in {"size", "access", data}:
        raise StacError(ENOENT, "")
    payload = fetched(mount, source, doc, siblings=siblings)
    if payload is None:
        raise StacError(ENOENT, "")
    if name == data:
        return payload
    if name == "size":
        return Blob(f"{payload.size}\n".encode())
    reader = mount.readers[payload.reach]
    return _access(reader.access(payload.url, payload.size), doc, data)


def _known(
    mount: Mount,
    source: Source,
    doc: Mapping[str, object],
    meta: Mapping[str, bytes],
    data: str,
) -> dict[str, Child]:
    found: dict[str, Child] = {n: Blob(d) for n, d in meta.items()}
    payload = ready(mount, source, doc)
    if payload is None:
        return found
    found |= {data: payload, "size": Blob(f"{payload.size}\n".encode())}
    strategy = mount.readers[payload.reach].strategy(payload.url)
    if strategy is not None:
        found["access"] = _access(strategy, doc, data)
    return found


def _access(strategy: str, doc: Mapping[str, object], data: str) -> Blob:
    return Blob(f"{strategy}\n{note(strategy, doc, data)}".encode())
