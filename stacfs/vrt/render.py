"""The XML of a VRT (§8.5)."""

import math
import xml.etree.ElementTree as ET
from collections.abc import Sequence

from stacfs.invalid import Invalid
from stacfs.vrt.band import Band
from stacfs.vrt.placed import MOST


def render(bands: Sequence[Band]) -> bytes | Invalid:
    """Return a VRT of ``bands`` on the finest grid that covers all sources.

    Coarser or shifted sources are placed through ``SrcRect`` and ``DstRect``.
    ElementTree escapes all text, so catalog data cannot change the structure.
    """
    grids = [b.grid for b in bands]
    if not grids or len({g.crs for g in grids}) > 1:
        return Invalid("the assets have different CRS")
    dx, dy = min(g.dx for g in grids), max(g.dy for g in grids)
    west, north = min(g.x for g in grids), max(g.y for g in grids)
    east = max(g.x + g.width * g.dx for g in grids)
    south = min(g.y + g.height * g.dy for g in grids)
    width = math.ceil((east - west) / dx - 1e-6)
    height = math.ceil((south - north) / dy - 1e-6)
    if max(width, height) > MOST:
        return Invalid("the grid that covers the assets is too large")
    root = ET.Element("VRTDataset", rasterXSize=str(width), rasterYSize=str(height))
    ET.SubElement(root, "SRS").text = grids[0].crs
    ET.SubElement(root, "GeoTransform").text = ", ".join(
        _num(v) for v in (west, dx, 0, north, 0, dy)
    )
    for number, band in enumerate(bands, start=1):
        _band(root, number, band, (west, north, dx, dy))
    ET.indent(root)
    return ET.tostring(root, encoding="unicode").encode() + b"\n"


def _band(
    root: ET.Element, number: int, band: Band, frame: tuple[float, float, float, float]
) -> None:
    west, north, dx, dy = frame
    grid = band.grid
    out = ET.SubElement(root, "VRTRasterBand", dataType=band.dtype, band=str(number))
    ET.SubElement(out, "Description").text = band.label
    if band.nodata is not None:
        ET.SubElement(out, "NoDataValue").text = band.nodata
    if band.color is not None:
        ET.SubElement(out, "ColorInterp").text = band.color
    source = ET.SubElement(out, "SimpleSource")
    ET.SubElement(source, "SourceFilename", relativeToVRT="1").text = band.path
    ET.SubElement(source, "SourceBand").text = str(band.index)
    ET.SubElement(
        source,
        "SourceProperties",
        RasterXSize=str(grid.width),
        RasterYSize=str(grid.height),
        DataType=band.dtype,
    )
    ET.SubElement(
        source,
        "SrcRect",
        xOff="0",
        yOff="0",
        xSize=str(grid.width),
        ySize=str(grid.height),
    )
    ET.SubElement(
        source,
        "DstRect",
        xOff=_num((grid.x - west) / dx),
        yOff=_num((grid.y - north) / dy),
        xSize=_num(grid.width * grid.dx / dx),
        ySize=_num(grid.height * grid.dy / dy),
    )


def _num(value: float) -> str:
    return str(int(value)) if value.is_integer() and abs(value) < 2**53 else repr(value)
