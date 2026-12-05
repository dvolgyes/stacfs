"""Normalization of one asset and its alternates (D26)."""

from collections.abc import Mapping
from pathlib import Path

from stacfs.stac.resolve import resolve


def asset(
    entry: Mapping[str, object], base: str | Path, where: str, removed: list[str]
) -> dict[str, object]:
    """Return the asset with absolute hrefs; drop local ones.

    A local ``href`` is removed from the asset; a local alternate is
    removed from ``alternate``.

    Args:
        entry: The asset object.
        base: The document URL, or the path of a local document.
        where: The place of the asset, recorded in ``removed``.
        removed: Receives the place of each dropped href.

    Returns:
        The normalized copy.
    """
    out = {key: item for key, item in entry.items() if key != "href"}
    if "href" in entry:
        url = resolve(entry["href"], base)
        if url is None:
            removed.append(where)
        else:
            out["href"] = url
    alternates = entry.get("alternate")
    if isinstance(alternates, Mapping):
        out["alternate"] = _alternates(alternates, base, where, removed)
    return out


def _alternates(
    alternates: Mapping[object, object],
    base: str | Path,
    where: str,
    removed: list[str],
) -> dict[str, object]:
    kept: dict[str, object] = {}
    for name, alt in alternates.items():
        if isinstance(alt, Mapping) and (url := resolve(alt.get("href"), base)):
            kept[str(name)] = dict(alt) | {"href": url}
        else:
            removed.append(f"{where} alternate {name}")
    return kept
