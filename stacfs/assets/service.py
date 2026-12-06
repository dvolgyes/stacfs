"""Which assets are tile service endpoints, not data (§8.1, D38)."""

from collections.abc import Mapping


def service(asset: Mapping[str, object]) -> bool:
    """Return whether the asset has the ``tiles`` role.

    Such an asset describes a tile server, for example a TileJSON document
    that a tiler renders per request; it holds no data of the item.
    """
    roles = asset.get("roles")
    return isinstance(roles, list) and "tiles" in roles
