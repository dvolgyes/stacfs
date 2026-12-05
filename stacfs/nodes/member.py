"""One asset of an object by key."""

from collections.abc import Mapping
from errno import ENOENT

from stacfs.errors import StacError


def member(doc: Mapping[str, object], key: str) -> Mapping[str, object]:
    """Return the asset ``key`` of ``doc``.

    Args:
        doc: A collection or an item.
        key: The asset key.

    Returns:
        The asset object.

    Raises:
        StacError: ``ENOENT`` when ``doc`` has no such asset object.
    """
    assets = doc.get("assets")
    found = assets.get(key) if isinstance(assets, Mapping) else None
    if not isinstance(found, Mapping):
        raise StacError(ENOENT, "")
    return found
