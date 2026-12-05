"""One band of a VRT and its source (§8.5)."""

from dataclasses import dataclass

from stacfs.vrt.grid import Grid


@dataclass(frozen=True)
class Band:
    """One VRT band, read from one band of an asset data file.

    :ivar label: The encoded asset key; the band description.
    :ivar path: The data file, relative to the VRT.
    :ivar index: The band in the data file, from 1.
    :ivar dtype: The GDAL data type.
    :ivar nodata: The nodata value as GDAL reads it, or ``None``.
    :ivar color: The GDAL color interpretation, or ``None``.
    :ivar grid: The grid of the data file.
    """

    label: str
    path: str
    index: int
    dtype: str
    nodata: str | None
    color: str | None
    grid: Grid
