"""The grid of an asset from its ``proj`` fields (§8.5)."""

import math
from collections.abc import Mapping

from stacfs.invalid import Invalid
from stacfs.vrt.crs import crs
from stacfs.vrt.grid import Grid

MOST = 2**31 - 1


def placed(fields: Mapping[str, object]) -> Grid | Invalid:
    """Return the grid from ``proj:shape``, ``proj:transform``, and the CRS.

    Only north-up grids without rotation are accepted.
    """
    ref = crs(fields)
    if isinstance(ref, Invalid):
        return ref
    shape = fields.get("proj:shape")
    if not (
        isinstance(shape, list)
        and len(shape) == 2
        and all(
            isinstance(n, int) and not isinstance(n, bool) and 0 < n <= MOST
            for n in shape
        )
    ):
        return Invalid("proj:shape is not two positive sizes")
    affine = _affine(fields.get("proj:transform"))
    if affine is None:
        return Invalid("proj:transform is not a north-up transform without rotation")
    dx, _, x, _, dy, y = affine
    return Grid(ref, x, y, dx, dy, shape[1], shape[0])


def _affine(value: object) -> tuple[float, ...] | None:
    if not (
        isinstance(value, list)
        and len(value) in {6, 9}
        and all(
            isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)
            for v in value
        )
        and value[6:] in ([], [0, 0, 1])
    ):
        return None
    dx, b, x, d, dy, y = (float(v) for v in value[:6])
    return (dx, b, x, d, dy, y) if dx > 0 > dy and b == d == 0 else None
