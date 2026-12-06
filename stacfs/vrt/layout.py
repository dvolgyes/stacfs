"""What the first image of a TIFF file holds (§8.5)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Layout:
    """The size, bands, and data type of the first image of a TIFF file.

    :ivar width: The number of columns.
    :ivar height: The number of rows.
    :ivar count: The number of bands.
    :ivar dtype: The GDAL data type of every band.
    :ivar nodata: The ``GDAL_NODATA`` text, or ``None``; not checked.
    """

    width: int
    height: int
    count: int
    dtype: str
    nodata: str | None
