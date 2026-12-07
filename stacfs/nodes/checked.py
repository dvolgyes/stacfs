"""The header check of a VRT whose band types come from a band table (§8.5)."""

from collections.abc import Callable, Sequence

from stacfs.data.blocks import BLOCK
from stacfs.invalid import Invalid
from stacfs.nodes.fetched import fetched
from stacfs.nodes.member import member
from stacfs.nodes.mount import Mount
from stacfs.nodes.source import Source
from stacfs.vrt.agrees import agrees
from stacfs.vrt.header import header
from stacfs.vrt.sources import sources
from stacfs.vrt.typed import Typed


def checked(
    mount: Mount, source: Source, typed: Typed, keys: Sequence[str]
) -> Callable[[], str | None] | None:
    """Return the check of the VRT of ``keys``; ``None`` when none is needed.

    Only assets whose types came from a band table are checked. The check
    reads the first block of each through the block cache and compares its
    TIFF header with the VRT bands. The header bytes are untrusted: they
    are only compared, and no text of them reaches the reason.

    Args:
        mount: The mount state.
        source: The provider of the item.
        typed: The item with its filled assets.
        keys: The asset keys of the VRT.

    Returns:
        A function that gives the first reason to refuse, or ``None``.
    """
    doubtful = tuple(dict.fromkeys(k for k in keys if k in typed.filled))
    if not doubtful:
        return None
    return lambda: next(
        (r for k in doubtful if (r := _reason(mount, source, typed, k)) is not None),
        None,
    )


def _reason(mount: Mount, source: Source, typed: Typed, key: str) -> str | None:
    label = mount.names.name(key)
    payload = fetched(mount, source, member(typed.doc, key))
    if payload is None:
        return f"{label}: no data file to check"
    layout = header(
        mount.readers[payload.reach].read(
            payload.url, 0, min(BLOCK, payload.size), payload.size
        )
    )
    if isinstance(layout, Invalid):
        return f"{label}: {layout.reason}"
    bands = sources(typed.doc, key, label)
    if isinstance(bands, Invalid):
        return bands.reason
    found = agrees(layout, bands)
    return found.reason if found is not None else None
