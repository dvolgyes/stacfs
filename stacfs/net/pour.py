"""Chunks written to a file with a size limit (§8.2)."""

from collections.abc import Iterable
from errno import EIO
from typing import IO

from stacfs.errors import StacError
from stacfs.net.bare import bare


def pour(chunks: Iterable[bytes], url: str, sink: IO[bytes], limit: int) -> int:
    """Write ``chunks`` to ``sink`` and return the number of bytes it took.

    A sink that takes fewer bytes than a chunk ends the copy.

    Args:
        chunks: The object content.
        url: The object URL, for the error message.
        sink: The open binary file.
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
        taken = sink.write(chunk)
        total += taken
        if taken < len(chunk):
            break
    return total
