"""Absolute hrefs in STAC documents; local hrefs removed (D26, §9.3)."""

from collections.abc import Mapping
from pathlib import Path

from stacfs.stac.asset import asset
from stacfs.stac.links import links
from stacfs.stac.normalized import Normalized


def normalize(doc: Mapping[str, object], base: str | Path) -> Normalized:
    """Resolve the hrefs of a document and drop the local ones.

    Links and asset alternates with a local href are removed; an asset
    with a local href loses its ``href``. The members of ``features`` and
    ``collections`` lists are processed the same way. ``doc`` is not
    changed.

    Args:
        doc: The parsed document.
        base: The URL it was read from, not its ``self`` link; a ``Path``
            for the local root of a mapped provider.

    Returns:
        The normalized copy and the removed places.
    """
    removed: list[str] = []
    out = _object(doc, base, "", removed)
    for key in ("features", "collections"):
        members = out.get(key)
        if isinstance(members, list):
            out[key] = [
                _object(item, base, f"{key}[{index}].", removed)
                if isinstance(item, Mapping)
                else item
                for index, item in enumerate(members)
            ]
    return Normalized(out, tuple(removed))


def _object(
    doc: Mapping[str, object], base: str | Path, where: str, removed: list[str]
) -> dict[str, object]:
    out = dict(doc)
    found = doc.get("links")
    if isinstance(found, list):
        out["links"] = links(found, base, where, removed)
    assets = doc.get("assets")
    if isinstance(assets, Mapping):
        out["assets"] = {
            str(key): asset(item, base, f"{where}assets/{key}", removed)
            if isinstance(item, Mapping)
            else item
            for key, item in assets.items()
        }
    return out
