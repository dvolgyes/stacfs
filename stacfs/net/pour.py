"""Chunks written to a file with a size limit (§8.2)."""

from collections.abc import Iterable
from errno import EIO

from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.sink import Sink


def pour(chunks: Iterable[bytes], url: str, sink: Sink, limit: int) -> int:
    """Write ``chunks`` to ``sink`` and return the number of bytes it took.

    A sink that takes fewer bytes than a chunk ends the copy.

    Args:
        chunks: The object content.
        url: The object URL, for the error message.
        sink: Takes the bytes.
        limit: The largest total accepted.

    Returns:
        The number of bytes taken.

    Raises:
        StacError: ``EIO`` as soon as the total passes ``limit``.
    """
    total = 0
    for chunk in chunks:
        if total + len(chunk) > limit:
            raise StacError(EIO, f"{bare(url)}: larger than {limit} bytes")
        taken = sink(chunk)
        total += taken
        if taken < len(chunk):
            break
    return total
