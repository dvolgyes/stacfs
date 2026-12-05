"""The CRS of an asset, in a form that GDAL cannot resolve to a file or a URL (§8.5)."""

import re
from collections.abc import Mapping

from stacfs.invalid import Invalid

FIELDS = ("proj:code", "proj:epsg", "proj:wkt2")
WKT_LIMIT = 65_536
_CODE = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,31}:[A-Za-z0-9_.]{1,32}")
_WKT = re.compile(
    r"\s*(?:PROJCRS|GEOGCRS|GEODCRS|PROJECTEDCRS|GEOGRAPHICCRS|GEODETICCRS"
    r"|COMPOUNDCRS|BOUNDCRS|DERIVEDPROJCRS|ENGCRS|ENGINEERINGCRS|VERTCRS"
    r"|VERTICALCRS|PROJCS|GEOGCS|GEOCCS|COMPD_CS)\[[^\x00-\x08\x0b\x0c\x0e-\x1f\x7f]*\]\s*"
)


def crs(fields: Mapping[str, object]) -> str | Invalid:
    """Return the CRS from the first of ``proj:code``, ``proj:epsg``, and ``proj:wkt2`` present.

    A code must have the form ``AUTH:CODE``, and WKT must start with a CRS
    keyword, so GDAL never treats the value as a file name or a URL. A
    present field with ``null`` means that the asset has no CRS.
    """
    for key in FIELDS:
        if key in fields:
            return _checked(key, fields[key])
    return Invalid("no CRS: proj:code, proj:epsg, and proj:wkt2 are absent")


def _checked(key: str, value: object) -> str | Invalid:
    if (
        key == "proj:epsg"
        and isinstance(value, int)
        and not isinstance(value, bool)
        and value > 0
    ):
        return f"EPSG:{value}"
    if key == "proj:code" and isinstance(value, str) and _CODE.fullmatch(value):
        return value
    if (
        key == "proj:wkt2"
        and isinstance(value, str)
        and len(value) <= WKT_LIMIT
        and _WKT.fullmatch(value)
    ):
        return value
    return Invalid(f"{key} is not a usable CRS")
