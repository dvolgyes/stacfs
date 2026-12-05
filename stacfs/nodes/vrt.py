"""The ``vrt/`` directory of an item (§8.5)."""

from collections.abc import Callable
from errno import ENOENT
from functools import cache

from stacfs.backends.doc import Doc
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.node import Node
from stacfs.vrt.build import build
from stacfs.vrt.truecolor import true_color

TRUE_COLOR = "true_color.vrt"
SUFFIX = ".vrt"


def vrt(
    mount: Mount, doc: Doc, keys: tuple[str, ...], rest: tuple[str, ...], path: str
) -> Node:
    """Return the ``vrt/`` directory of an item, or one VRT file in it.

    ``true_color.vrt`` is listed when it can be built. ``{k1}+{k2}+….vrt``
    resolves for the shown asset keys, with ``%2B`` for a ``+`` in a key.
    VRTs are built from metadata only, so a listing sends no request. A
    VRT that cannot be built does not exist; the error log says why.

    Args:
        mount: The mount state.
        doc: The item.
        keys: The shown asset keys.
        rest: Empty for the directory, else one file name.
        path: The mount path of the item directory.

    Returns:
        The node.

    Raises:
        StacError: ``ENOENT`` for a name that does not exist.
    """
    if not rest:
        chosen = true_color(doc, keys)
        made = cache(lambda: build(doc, chosen, mount.names.name) if chosen else None)
        return Folder(
            lambda: [TRUE_COLOR] if isinstance(made(), bytes) else [],
            known=lambda: (
                {TRUE_COLOR: Blob(d)} if isinstance(d := made(), bytes) else {}
            ),
        )
    wanted = _wanted(rest, doc, keys, mount.names.decode)
    if wanted is None:
        raise StacError(ENOENT, "")
    found = (
        build(doc, wanted, mount.names.name) if isinstance(wanted, tuple) else wanted
    )
    if isinstance(found, Invalid):
        mount.log.add(f"{path}/vrt/{rest[0]}", found.reason)
        raise StacError(ENOENT, "")
    return Blob(found)


def _wanted(
    rest: tuple[str, ...],
    doc: Doc,
    keys: tuple[str, ...],
    decode: Callable[[str], str | None],
) -> tuple[str, ...] | Invalid | None:
    name = rest[0]
    if len(rest) > 1 or not name.endswith(SUFFIX):
        return None
    if name == TRUE_COLOR:
        found = true_color(doc, keys)
        return found or Invalid("no one-band red, green, and blue assets with a grid")
    parts = [
        decode(p.replace("%2B", "+")) for p in name.removesuffix(SUFFIX).split("+")
    ]
    return (
        tuple(p for p in parts if p in keys) if all(p in keys for p in parts) else None
    )
