"""Band types from a trusted table, for assets without them (§8.5)."""

from collections.abc import Mapping, Sequence
from fnmatch import fnmatchcase

from stacfs.assets.named import KEY_LIMIT
from stacfs.backends.doc import Doc
from stacfs.vrt.fill import Fill
from stacfs.vrt.typed import Typed


def filled(
    doc: Doc, keys: tuple[str, ...], fills: Sequence[Fill], where: tuple[str, str]
) -> Typed:
    """Return the item with ``raster:bands`` from the first matching fill.

    An asset with a ``data_type`` in ``raster:bands`` or ``bands`` keeps it.
    The others get the bands of the first fill whose globs match ``where``
    and whose ``key`` fully matches. ``doc`` itself is not changed, so
    ``item.json`` still shows the catalog.

    Args:
        doc: The item.
        keys: The shown asset keys.
        fills: The trusted table, in order.
        where: The encoded provider and collection names.

    Returns:
        The item, its keys, and the keys that were filled.
    """
    found = doc.get("assets")
    assets: Mapping[str, object] = found if isinstance(found, Mapping) else {}
    changed: dict[str, object] = {}
    for key in keys:
        asset = assets.get(key)
        fill = _fill(key, asset, fills, where)
        if fill is not None and isinstance(asset, Mapping):
            changed[key] = {**asset, "raster:bands": _bands(fill, asset)}
    if not changed:
        return Typed(doc, keys, frozenset())
    return Typed(doc | {"assets": {**assets, **changed}}, keys, frozenset(changed))


def _fill(
    key: str, asset: object, fills: Sequence[Fill], where: tuple[str, str]
) -> Fill | None:
    if not isinstance(asset, Mapping) or len(key) > KEY_LIMIT:
        return None
    types = asset.get("raster:bands", asset.get("bands"))
    if isinstance(types, list) and any(
        isinstance(t, Mapping) and "data_type" in t for t in types
    ):
        return None
    return next(
        (
            f
            for f in fills
            if fnmatchcase(where[0], f.provider)
            and fnmatchcase(where[1], f.collection)
            and f.key.fullmatch(key)
        ),
        None,
    )


def _bands(fill: Fill, asset: Mapping[str, object]) -> list[dict[str, float | str]]:
    names = asset.get("eo:bands", asset.get("bands"))
    many = len(names) if isinstance(names, list) and len(fill.bands) == 1 else 1
    return [
        {"data_type": t} | ({} if n is None else {"nodata": n})
        for t, n in fill.bands * max(many, 1)
    ]
