"""The URL that the data file of an asset reads (§9.2)."""

from collections.abc import Mapping


def href(asset: Mapping[str, object], alternate: str | None) -> str | None:
    """Return the provider's alternate href when the asset has one, else its href."""
    alternates = asset.get("alternate")
    if alternate and isinstance(alternates, Mapping):
        alt = alternates.get(alternate)
        found = alt.get("href") if isinstance(alt, Mapping) else None
        if isinstance(found, str):
            return found
    found = asset.get("href")
    return found if isinstance(found, str) else None
