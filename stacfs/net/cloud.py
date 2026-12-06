"""Anonymous object-store URLs as HTTPS URLs (§9.4)."""

import re
from dataclasses import dataclass, field
from errno import EACCES, EIO
from urllib.parse import quote

import httpx2

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.errors import StacError
from stacfs.net.split import split

_BUCKET = re.compile(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]")
_GCS = re.compile(r"[a-z0-9][a-z0-9._-]{1,220}[a-z0-9]")
_REGION = re.compile(r"[a-z]{2}(-[a-z]+)+-[0-9]{1,2}")


@dataclass(frozen=True)
class Cloud:
    """Map ``s3://`` and ``gs://`` URLs to public HTTPS endpoints.

    An S3 bucket is read in its own region, from the ``x-amz-bucket-region``
    header of one HEAD request per bucket, cached for the mount. Bucket
    names and regions are validated before they become part of a host name;
    a bucket name with dots uses path-style URLs, because virtual-host TLS
    fails for it.

    :ivar client: HTTP client for the region lookups.
    :ivar _regions: Bucket to region.
    """

    client: httpx2.Client
    _regions: Memo[str, str] = field(
        default_factory=lambda: Memo(Bound(items=4096)), init=False, repr=False
    )

    def https(self, url: str) -> str:
        """Return the HTTPS URL of an object-store URL; other URLs unchanged.

        The query is kept, for object listings. A URL that does not parse is
        returned unchanged; the request refuses it.

        Args:
            url: The URL.

        Returns:
            The HTTPS URL.

        Raises:
            StacError: ``EACCES`` for an invalid bucket name or an ``az``
                URL, which names no storage account.
        """
        parts = split(url)
        if parts is None:
            return url
        bucket, key = (
            parts.netloc,
            quote(parts.path.lstrip("/"), safe="/-_.~!$&'()*+,;=:@"),
        )
        if parts.query:
            key = f"{key}?{parts.query}"
        match parts.scheme:
            case "s3" if _BUCKET.fullmatch(bucket) and ".." not in bucket:
                region = self._regions.get(bucket, lambda: self._region(bucket))
                if "." in bucket:
                    return f"https://s3.{region}.amazonaws.com/{bucket}/{key}"
                return f"https://{bucket}.s3.{region}.amazonaws.com/{key}"
            case "gs" if _GCS.fullmatch(bucket):
                return f"https://storage.googleapis.com/{bucket}/{key}"
            case "s3" | "gs" | "az" | "abfs":
                raise StacError(
                    EACCES, f"{parts.scheme} URL without a usable bucket or account"
                )
            case _:
                return url

    def _region(self, bucket: str) -> str:
        url = f"https://s3.amazonaws.com/{bucket}"
        try:
            region = self.client.head(url).headers.get("x-amz-bucket-region", "")
        except httpx2.HTTPError:
            raise StacError(EIO, f"HEAD {url}: no answer") from None
        if not _REGION.fullmatch(region):
            raise StacError(EIO, f"HEAD {url}: no valid x-amz-bucket-region")
        return region
