"""The data file of one asset (§8, §9.2)."""

from collections.abc import Mapping

from stacfs.nodes.href import href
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
    url = href(asset, source.alternate)
    if url is None:
        return None
    return Payload(url, mount.reader.size(url, asset.get("file:size")))
