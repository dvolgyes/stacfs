"""The object listings that measure an item's files in Azure Blob or S3 (§8.3).

One List Blobs or ListObjectsV2 request gives the sizes of all objects
under a directory; :func:`stacfs.net.listed.sizes` reads the reply.
"""

import re
from collections.abc import Iterable
from itertools import takewhile
from urllib.parse import quote, unquote

from stacfs.net.listing import MOST, Listing
from stacfs.net.split import split

_AZURE = re.compile(r"[a-z0-9]{3,24}\.blob\.core\.windows\.net")
_PATH = re.compile(r"s3(?:[.-][a-z0-9-]+)*\.amazonaws\.com")
_VIRTUAL = re.compile(
    r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]\.s3(?:[.-][a-z0-9-]+)*\.amazonaws\.com"
)
_S3 = f"list-type=2&max-keys={MOST}&prefix="
_BLOBS = f"restype=container&comp=list&maxresults={MOST}&prefix="


def listings(urls: Iterable[str]) -> list[Listing]:
    """Return one listing per store that holds at least two of ``urls``.

    A listing covers the deepest directory common to its objects; objects
    at the top of a container or bucket, and URLs with a query, are not
    listed.

    Args:
        urls: Object URLs.

    Returns:
        The listings, in the order of their first object.
    """
    groups: dict[tuple[str, str], dict[str, str]] = {}
    for url in urls:
        found = _place(url)
        if found is not None:
            base, root, name = found
            groups.setdefault((base, root), {})[name] = url
    result: list[Listing] = []
    for (base, root), names in groups.items():
        common = _common(names)
        if len(names) > 1 and common:
            result.append(Listing(base + quote(common, safe="/-_.~"), root, names))
    return result


def _place(url: str) -> tuple[str, str, str] | None:
    parts = split(url)
    if parts is None or parts.query or parts.fragment or not parts.hostname:
        return None
    host, path = parts.hostname, parts.path.lstrip("/")
    first, _, rest = path.partition("/")
    match parts.scheme:
        case "s3":
            return f"s3://{host}/?{_S3}", host, path
        case "https" if _AZURE.fullmatch(host) and first:
            return f"https://{host}/{first}?{_BLOBS}", f"{host}/{first}", unquote(rest)
        case "https" if _PATH.fullmatch(host) and first:
            return f"https://{host}/{first}/?{_S3}", f"{host}/{first}", unquote(rest)
        case "https" if _VIRTUAL.fullmatch(host):
            return f"https://{host}/?{_S3}", host, unquote(path)
    return None


def _common(names: Iterable[str]) -> str:
    folders = [name.split("/")[:-1] for name in names]
    shared = takewhile(lambda parts: len(set(parts)) == 1, zip(*folders, strict=False))
    return "".join(f"{parts[0]}/" for parts in shared)
