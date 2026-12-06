"""The ``asset_bands`` table of the config file (§8.5)."""

import math
import re
from collections.abc import Mapping

from stacfs.config.groups import groups
from stacfs.invalid import Invalid
from stacfs.vrt.bands import SPECIAL, TYPES
from stacfs.vrt.fill import Fill, Nodata

_RULE = frozenset({"key", "bands"})
_BAND = frozenset({"data_type", "nodata"})


def asset_bands(value: object) -> tuple[Fill, ...] | Invalid:
    """Return the band table of an ``asset_bands`` list, in order.

    Groups match as in ``asset_names``. Each rule has a ``key`` pattern and
    a non-empty ``bands`` list of a STAC ``data_type`` and an optional
    ``nodata``: a finite number, ``nan``, ``inf``, or ``-inf``. Refusals
    name the place, never a value.

    Args:
        value: The parsed list.

    Returns:
        The table, or why one rule is refused.
    """
    return groups(value, "asset_bands", _rule)


def _rule(item: object, match: Mapping[str, str], where: str) -> Fill | Invalid:
    if not (
        isinstance(item, dict) and set(item) == _RULE and isinstance(item["key"], str)
    ):
        return Invalid(f"config: {where} needs exactly key, as text, and bands")
    try:
        key = re.compile(item["key"])
    except re.error:
        return Invalid(f"config: {where}.key is not a valid regular expression")
    bands = item["bands"]
    if not isinstance(bands, list) or not bands:
        return Invalid(f"config: {where}.bands must be a list of one or more bands")
    found: list[tuple[str, Nodata]] = []
    for index, band in enumerate(bands):
        made = _band(band)
        if made is None:
            return Invalid(
                f"config: {where}.bands[{index}] needs a supported data_type "
                "and, if any, a nodata of a finite number, nan, inf, or -inf"
            )
        found.append(made)
    return Fill(
        key, tuple(found), match.get("provider", "*"), match.get("collection", "*")
    )


def _band(band: object) -> tuple[str, Nodata] | None:
    if not (isinstance(band, dict) and "data_type" in band and set(band) <= _BAND):
        return None
    dtype, nodata = band["data_type"], band.get("nodata")
    if not isinstance(dtype, str) or dtype not in TYPES:
        return None
    if nodata is None or (isinstance(nodata, str) and nodata in SPECIAL):
        return dtype, nodata
    if (
        isinstance(nodata, int | float)
        and not isinstance(nodata, bool)
        and math.isfinite(nodata)
    ):
        return dtype, nodata
    return None
