"""The assets of ``true_color.vrt`` (§8.5)."""

from collections.abc import Sequence

from stacfs.backends.doc import Doc
from stacfs.invalid import Invalid
from stacfs.vrt.sources import sources

ORDER = ("Red", "Green", "Blue")


def true_color(doc: Doc, keys: Sequence[str]) -> tuple[str, ...] | None:
    """Return the red, green, and blue assets among ``keys``; ``None`` when one is missing.

    Each must have one band with that common name and a usable grid. Among
    several, the finest grid wins, then catalog order.
    """
    found = tuple(k for c in ORDER if (k := _finest(doc, keys, c)) is not None)
    return found if len(found) == len(ORDER) else None


def _finest(doc: Doc, keys: Sequence[str], color: str) -> str | None:
    ranked = [
        (made[0].grid.dx, index, key)
        for index, key in enumerate(keys)
        if not isinstance(made := sources(doc, key, key), Invalid)
        and len(made) == 1
        and made[0].color == color
    ]
    return min(ranked)[2] if ranked else None
