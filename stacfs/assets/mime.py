"""The extension of an asset data file (§8.1)."""

import re
from pathlib import PurePosixPath
from types import MappingProxyType

from stacfs.net.split import split

MIME = MappingProxyType(
    {
        "image/tiff": "tif",
        "image/tiff; application=geotiff": "tif",
        "image/tiff; application=geotiff; profile=cloud-optimized": "tif",
        "image/jp2": "jp2",
        "image/png": "png",
        "image/jpeg": "jpg",
        "image/webp": "webp",
        "application/json": "json",
        "application/geo+json": "geojson",
        "application/xml": "xml",
        "text/xml": "xml",
        "text/html": "html",
        "text/plain": "txt",
        "text/csv": "csv",
        "application/zip": "zip",
        "application/x-netcdf": "nc",
        "application/netcdf": "nc",
        "application/x-hdf": "hdf",
        "application/x-hdf5": "h5",
        "application/vnd+zarr": "zarr",
        "application/vnd.apache.parquet": "parquet",
        "application/x-parquet": "parquet",
        "application/vnd.laszip+copc": "copc.laz",
        "application/pdf": "pdf",
    }
)

_SUFFIX = re.compile(r"[A-Za-z0-9]{1,16}")


def extension(href: object, mime: object) -> str:
    """Return the extension: the href path suffix, else the MIME map, else ``bin``.

    A suffix counts only when it is 1 to 16 ASCII letters and digits, so
    ``$value`` and ``.tif%3F`` give no suffix.

    Args:
        href: The asset's primary ``href``.
        mime: The asset's ``type``.

    Returns:
        The extension without its dot.
    """
    parts = split(href) if isinstance(href, str) else None
    suffix = PurePosixPath(parts.path).suffix[1:] if parts else ""
    if _SUFFIX.fullmatch(suffix):
        return suffix
    if isinstance(mime, str):
        found = MIME.get("; ".join(p.strip() for p in mime.lower().split(";")))
        if found:
            return found
    return "bin"
