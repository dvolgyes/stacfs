"""On-demand product zips of the Copernicus Data Space (D36)."""

from stacfs.assets.product_id import product_id


def ondemand(provider: str, href: object) -> bool:
    """Return whether the asset href of ``provider`` is an on-demand zip (``product_id``)."""
    return product_id(provider, href) is not None
