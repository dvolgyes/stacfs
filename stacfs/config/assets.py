"""The asset sections of the config file: ``asset_names`` and ``asset_bands``."""

from collections.abc import Mapping

from stacfs.assets.rule import Rule
from stacfs.config.bands import asset_bands
from stacfs.config.names import asset_names
from stacfs.invalid import Invalid
from stacfs.vrt.fill import Fill


def assets(
    doc: Mapping[str, object],
) -> tuple[tuple[Rule, ...], tuple[Fill, ...]] | Invalid:
    """Return the rename rules and the band table of the config, each in order.

    Args:
        doc: The top-level mapping of the config.

    Returns:
        The rules and the table, or why one entry is refused.
    """
    names = asset_names(doc.get("asset_names", []))
    if isinstance(names, Invalid):
        return names
    bands = asset_bands(doc.get("asset_bands", []))
    if isinstance(bands, Invalid):
        return bands
    return names, bands
