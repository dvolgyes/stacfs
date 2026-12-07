"""The data file of one asset (§8, §9.2)."""

from collections.abc import Iterable, Iterator, Mapping

from stacfs.nodes.href import href
from stacfs.nodes.mount import Mount
from stacfs.nodes.payload import Payload
from stacfs.nodes.source import Source


def fetched(
    mount: Mount,
    source: Source,
    asset: Mapping[str, object],
    *,
    siblings: Iterable[Mapping[str, object]] = (),
) -> Payload | None:
    """Return the data file of ``asset``, or ``None`` when it has no URL to read.

    The provider's alternate href is read when it has one (§9.2); else the
    primary href. The size is ``file:size``, else a HEAD, else the spool.
    A size that needs a request also measures the ``siblings`` of unknown
    size in the background (§8.3).
    """
    url = href(asset, source.alternate)
    if url is None:
        return None
    size = mount.readers[source.spec.reach].size(
        url, asset.get("file:size"), siblings=lambda: _unknown(mount, source, siblings)
    )
    return Payload(url, size, source.spec.reach)


def _unknown(
    mount: Mount, source: Source, assets: Iterable[Mapping[str, object]]
) -> Iterator[str]:
    for asset in assets:
        url = href(asset, source.alternate)
        known = mount.readers[source.spec.reach].known
        if url is not None and known(url, asset.get("file:size")) is None:
            yield url
