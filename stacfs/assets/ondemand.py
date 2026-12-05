"""On-demand product zips of the Copernicus Data Space (D36)."""

import re

from stacfs.net.split import split

PROVIDER = "copernicus_dataspace"

_PATH = re.compile(
    r"/odata/v1/Products\("
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    r"\)/\$value"
)


def ondemand(provider: str, href: object) -> bool:
    """Return whether the asset href of ``provider`` is an on-demand zip.

    The decision uses the normalized href only: origin
    ``https://download.dataspace.copernicus.eu`` and path
    ``/odata/v1/Products({uuid})/$value`` with a lowercase UUID, without query.
    """
    parts = split(href) if provider == PROVIDER and isinstance(href, str) else None
    return bool(
        parts
        and parts.scheme == "https"
        and parts.netloc == "download.dataspace.copernicus.eu"
        and not parts.query
        and _PATH.fullmatch(parts.path)
    )
