"""Normalization of a ``links`` list (D26)."""

from collections.abc import Mapping
from pathlib import Path

from stacfs.stac.resolve import resolve


def links(
    items: list[object], base: str | Path, where: str, removed: list[str]
) -> list[object]:
    """Return the links with absolute hrefs; drop those with a local href.

    Args:
        items: The ``links`` list.
        base: The document URL, or the path of a local document.
        where: Prefix of the places recorded in ``removed``.
        removed: Receives ``{where}links[{index}] ({rel})`` per dropped link.

    Returns:
        The kept links; members that are not objects are kept unchanged.
    """
    kept: list[object] = []
    for index, link in enumerate(items):
        if not isinstance(link, Mapping):
            kept.append(link)
            continue
        url = resolve(link.get("href"), base)
        if url is None:
            removed.append(f"{where}links[{index}] ({link.get('rel')})")
        else:
            kept.append(dict(link) | {"href": url})
    return kept
