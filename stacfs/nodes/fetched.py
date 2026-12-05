"""The data file of one asset (§8, §9.2)."""

from collections.abc import Mapping

from stacfs.nodes.mount import Mount
from stacfs.nodes.payload import Payload
from stacfs.nodes.source import Source


def fetched(
    mount: Mount, source: Source, asset: Mapping[str, object]
) -> Payload | None:
    """Return the data file of ``asset``, or ``None`` when it has no URL to read.

    The provider's alternate href is read when it has one (§9.2); else the
    primary href. The size is ``file:size``, else a HEAD, else the spool.
    """
    url = _url(asset, source.alternate)
    if url is None:
        return None
    return Payload(url, mount.reader.size(url, asset.get("file:size")))


def _url(asset: Mapping[str, object], alternate: str | None) -> str | None:
    alternates = asset.get("alternate")
    if alternate and isinstance(alternates, Mapping):
        alt = alternates.get(alternate)
        href = alt.get("href") if isinstance(alt, Mapping) else None
        if isinstance(href, str):
            return href
    href = asset.get("href")
    return href if isinstance(href, str) else None
