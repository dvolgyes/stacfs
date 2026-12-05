"""The pixel grid of one raster asset (§8.5)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Grid:
    """A north-up pixel grid.

    :ivar crs: The CRS as GDAL reads it: ``AUTH:CODE`` or WKT.
    :ivar x: The west edge.
    :ivar y: The north edge.
    :ivar dx: The pixel width; positive.
    :ivar dy: The pixel height; negative.
    :ivar width: The number of columns.
    :ivar height: The number of rows.
    """

    crs: str
    x: float
    y: float
    dx: float
    dy: float
    width: int
    height: int
