"""The data file of one asset when it needs no request (§11)."""

from collections.abc import Mapping

from stacfs.nodes.href import href
from stacfs.nodes.mount import Mount
from stacfs.nodes.payload import Payload
from stacfs.nodes.source import Source


def ready(mount: Mount, source: Source, asset: Mapping[str, object]) -> Payload | None:
    """Return what ``fetched`` gives when it needs no request, else ``None``."""
    url = href(asset, source.alternate)
    if url is None:
        return None
    size = mount.readers[source.spec.reach].known(url, asset.get("file:size"))
    return None if size is None else Payload(url, size, source.spec.reach)
