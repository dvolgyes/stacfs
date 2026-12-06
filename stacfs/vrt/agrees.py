"""Whether a data file holds what the VRT bands of its asset say (§8.5)."""

import math
import re
from collections.abc import Sequence

from stacfs.invalid import Invalid
from stacfs.vrt.band import Band
from stacfs.vrt.layout import Layout

_NUMBER = re.compile(
    r"[+-]?(?:(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?|nan|inf|infinity)", re.IGNORECASE
)


def agrees(layout: Layout, bands: Sequence[Band]) -> Invalid | None:
    """Return why the file of ``layout`` differs from ``bands``, or ``None``.

    The band count, the data type, the grid size, and the nodata value must
    match. The reason names the asset by its band label and quotes no text
    from the file.

    Args:
        layout: What the file holds.
        bands: The VRT bands of one asset, in file order.

    Returns:
        ``None`` when they agree, else why not.
    """
    label = bands[0].label if bands else "?"
    grid = bands[0].grid if bands else None
    if len(bands) != layout.count:
        problem = f"the file has {layout.count} bands, the band table {len(bands)}"
    elif any(b.dtype != layout.dtype for b in bands):
        problem = f"the file holds {layout.dtype}, not {bands[0].dtype}"
    elif grid is not None and (grid.width, grid.height) != (
        layout.width,
        layout.height,
    ):
        problem = (
            f"the file is {layout.width}x{layout.height}, "
            f"proj:shape says {grid.width}x{grid.height}"
        )
    elif not all(_same(b.nodata, layout.nodata) for b in bands):
        problem = "the nodata values of the file and the band table differ"
    else:
        return None
    return Invalid(f"{label}: {problem}")


def _same(table: str | None, file: str | None) -> bool:
    if table is None or file is None:
        return table is file
    if not (_NUMBER.fullmatch(table) and _NUMBER.fullmatch(file)):
        return False
    a, b = float(table), float(file)
    return a == b or (math.isnan(a) and math.isnan(b))
