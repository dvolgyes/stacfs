"""How a provider shows packed products as directories (§8.7)."""

from dataclasses import dataclass

from stacfs.products.tree import Lister
from stacfs.zips.unzip import Unzip


@dataclass(frozen=True)
class Packed:
    """The loaders of packed product directories.

    :ivar tree: Loads the unpacked product trees of the Copernicus Data
        Space (``Product/``, D32).
    :ivar unzip: Reads zip assets as ``product.zip/`` directories (D34).
    """

    tree: Lister | None = None
    unzip: Unzip | None = None
