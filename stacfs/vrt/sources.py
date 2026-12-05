"""The VRT bands of one asset of an item, with mount-relative paths (§8.5)."""

from collections import ChainMap
from collections.abc import Mapping

from stacfs.assets.mime import extension
from stacfs.backends.doc import Doc
from stacfs.invalid import Invalid
from stacfs.vrt.band import Band
from stacfs.vrt.bands import bands


def sources(doc: Doc, key: str, label: str) -> tuple[Band, ...] | Invalid:
    """Return the bands of asset ``key``, read from ``../assets/{label}/data.{ext}``.

    Asset fields win over item properties of the same name.

    Args:
        doc: The item.
        key: The asset key.
        label: The encoded asset key.

    Returns:
        The bands, or why the asset cannot be a source.
    """
    assets = doc.get("assets")
    asset = assets.get(key) if isinstance(assets, Mapping) else None
    if not isinstance(asset, Mapping):
        return Invalid(f"{label}: no such asset")
    props = doc.get("properties")
    fields = ChainMap(dict(asset), dict(props) if isinstance(props, Mapping) else {})
    ext = extension(asset.get("href"), asset.get("type"))
    return bands(asset, fields, f"../assets/{label}/data.{ext}", label)
