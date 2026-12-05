"""The VRT of a list of item assets (§8.5)."""

from collections.abc import Callable, Sequence

from stacfs.backends.doc import Doc
from stacfs.invalid import Invalid
from stacfs.vrt.band import Band
from stacfs.vrt.render import render
from stacfs.vrt.sources import sources


def build(doc: Doc, keys: Sequence[str], name: Callable[[str], str]) -> bytes | Invalid:
    """Return the VRT of the assets ``keys`` of item ``doc``, in that band order.

    It reads STAC metadata only, never a file header.

    Args:
        doc: The item.
        keys: The asset keys.
        name: Encodes an asset key as its file name.

    Returns:
        The VRT, or why it cannot be built; the reason names encoded keys.
    """
    found: list[Band] = []
    for key in keys:
        made = sources(doc, key, name(key))
        if isinstance(made, Invalid):
            return made
        found.extend(made)
    return render(found)
