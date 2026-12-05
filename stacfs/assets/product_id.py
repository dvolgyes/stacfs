"""The product of a Copernicus Data Space zip href (D32, D36)."""

import re

from stacfs.net.split import split

PROVIDER = "copernicus_dataspace"

_PATH = re.compile(
    r"/odata/v1/Products\("
    r"(?P<uuid>[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})"
    r"\)/\$value"
)


def product_id(provider: str, href: object) -> str | None:
    """Return the product UUID of an on-demand zip href of ``provider``, else ``None``.

    The decision uses the normalized href only: origin
    ``https://download.dataspace.copernicus.eu`` and path
    ``/odata/v1/Products({uuid})/$value`` with a lowercase UUID, without query.
    """
    parts = split(href) if provider == PROVIDER and isinstance(href, str) else None
    if not (
        parts
        and parts.scheme == "https"
        and parts.netloc == "download.dataspace.copernicus.eu"
        and not parts.query
    ):
        return None
    found = _PATH.fullmatch(parts.path)
    return found["uuid"] if found else None
