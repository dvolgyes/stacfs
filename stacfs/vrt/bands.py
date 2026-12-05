"""The VRT bands of one asset (§8.5)."""

import math
from collections.abc import Mapping, Sequence
from types import MappingProxyType

from stacfs.invalid import Invalid
from stacfs.vrt.band import Band
from stacfs.vrt.placed import placed

TYPES = MappingProxyType(
    {
        "int8": "Int8",
        "uint8": "Byte",
        "int16": "Int16",
        "uint16": "UInt16",
        "int32": "Int32",
        "uint32": "UInt32",
        "int64": "Int64",
        "uint64": "UInt64",
        "float32": "Float32",
        "float64": "Float64",
        "cint16": "CInt16",
        "cint32": "CInt32",
        "cfloat32": "CFloat32",
        "cfloat64": "CFloat64",
    }
)
COLORS = MappingProxyType({"red": "Red", "green": "Green", "blue": "Blue"})
SPECIAL = frozenset({"nan", "inf", "-inf"})


def bands(
    asset: Mapping[str, object], fields: Mapping[str, object], path: str, label: str
) -> tuple[Band, ...] | Invalid:
    """Return one band per entry of ``raster:bands``, or of STAC 1.1 ``bands``.

    Args:
        asset: The asset object.
        fields: The asset fields over the item properties, for the grid.
        path: The data file, relative to the VRT.
        label: The encoded asset key, for the description and refusals.

    Returns:
        The bands, or why the asset cannot be a source.
    """
    grid = placed(fields)
    if isinstance(grid, Invalid):
        return Invalid(f"{label}: {grid.reason}")
    types = asset.get("raster:bands", asset.get("bands"))
    names = asset.get("eo:bands", asset.get("bands"))
    if not isinstance(types, list) or not types:
        return Invalid(f"{label}: no data type in raster:bands or bands")
    found: list[Band] = []
    for index, entry in enumerate(types):
        kind = _kind(entry if isinstance(entry, Mapping) else {}, asset)
        if isinstance(kind, Invalid):
            return Invalid(f"{label}: {kind.reason}")
        color = COLORS.get(_common(names, index) or "")
        found.append(Band(label, path, index + 1, *kind, color, grid))
    return tuple(found)


def _kind(
    entry: Mapping[str, object], asset: Mapping[str, object]
) -> tuple[str, str | None] | Invalid:
    dtype = entry.get("data_type")
    if not isinstance(dtype, str) or dtype not in TYPES:
        return Invalid("no supported data type in raster:bands or bands")
    nodata = entry.get("nodata", asset.get("nodata"))
    if nodata is None or (isinstance(nodata, str) and nodata in SPECIAL):
        return TYPES[dtype], nodata
    if isinstance(nodata, int | float) and not isinstance(nodata, bool):
        return (
            (TYPES[dtype], repr(nodata))
            if math.isfinite(nodata)
            else Invalid("nodata is not finite")
        )
    return Invalid("nodata is not a number")


def _common(names: object, index: int) -> str | None:
    entry = names[index] if isinstance(names, Sequence) and index < len(names) else None
    if not isinstance(entry, Mapping):
        return None
    found = entry.get("common_name", entry.get("eo:common_name"))
    return found if isinstance(found, str) else None
