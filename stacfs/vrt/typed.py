"""An item with the band types of a band table (§8.5)."""

from dataclasses import dataclass

from stacfs.backends.doc import Doc


@dataclass(frozen=True)
class Typed:
    """An item whose untyped assets have the types of a band table.

    :ivar doc: The item, with ``raster:bands`` set on the filled assets.
    :ivar keys: The shown asset keys.
    :ivar filled: The keys whose types come from the table; their files are
        checked when a VRT of them opens.
    """

    doc: Doc
    keys: tuple[str, ...]
    filled: frozenset[str]
