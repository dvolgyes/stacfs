"""Directories of the keys of a nested object: ``properties/``, ``summaries/`` (§7)."""

from collections.abc import Mapping
from errno import ENOENT

from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.project.keys import keys


def nested(mount: Mount, value: object, rest: tuple[str, ...]) -> Node:
    """Return the directory of the keys of ``value``, or the file ``rest[0]``.

    Args:
        mount: The mount state.
        value: The nested object; anything else does not exist.
        rest: Empty for the directory, else one file name.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a name that does not exist.
    """
    if not isinstance(value, Mapping) or len(rest) > 1:
        raise StacError(ENOENT, "")
    found = keys({str(k): v for k, v in value.items()}, frozenset(), mount.names)
    if not rest:
        return Folder(
            lambda: list(found), known=lambda: {n: Blob(d) for n, d in found.items()}
        )
    if rest[0] not in found:
        raise StacError(ENOENT, "")
    return Blob(found[rest[0]])
