"""The item value of a ``results.tsv`` column, with fallbacks (§5.2)."""

from typing import TypeGuard

from stacfs.backends.doc import Doc


def stated(doc: Doc, props: Doc, key: str) -> object:
    """Return the item property ``key``, else its fallback, else ``None``.

    ``proj:code`` falls back to ``EPSG:<proj:epsg>``, the form of the older
    projection extension. ``gsd`` falls back to the finest asset ``gsd``,
    for catalogs that state it per band only.
    """
    found = props.get(key)
    if found is not None:
        return found
    if key == "proj:code":
        epsg = props.get("proj:epsg")
        return f"EPSG:{epsg}" if _positive(epsg) else None
    if key == "gsd":
        assets = doc.get("assets")
        sizes = [
            asset.get("gsd")
            for asset in (assets.values() if isinstance(assets, dict) else ())
            if isinstance(asset, dict)
        ]
        return min((s for s in sizes if _positive(s)), default=None)
    return None


def _positive(value: object) -> TypeGuard[float]:
    return isinstance(value, int | float) and not isinstance(value, bool) and value > 0
