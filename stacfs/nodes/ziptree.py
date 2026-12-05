"""The member tree of a zip data file (§8.7, D34)."""

from collections.abc import Callable
from errno import EIO, ENOENT

from stacfs.errors import StacError
from stacfs.nodes.payload import Payload
from stacfs.zips.layout import Layout
from stacfs.zips.unzip import Unzip


def ziptree(
    unzip: Unzip, data: Callable[[], Payload | None], origin: str
) -> tuple[Payload, Layout]:
    """Return the zip data file and its member tree.

    Args:
        unzip: Reads and caches member trees.
        data: Returns the zip data file; may send a HEAD for its size.
        origin: The mount path of the zip data file.

    Returns:
        The data file and its member tree.

    Raises:
        StacError: ``ENOENT`` when the asset has no URL; ``EIO``, naming
            ``origin``, when the central directory cannot be read.
    """
    found = data()
    if found is None:
        raise StacError(ENOENT, "")
    try:
        return found, unzip.layout(found.url, found.size)
    except StacError as error:
        raise StacError(
            EIO, f"{origin}: {error.message or 'the zip cannot be read'}"
        ) from None
