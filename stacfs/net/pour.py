"""Chunks written to a file with a size limit (§8.2)."""

from collections.abc import Iterable
from errno import EIO
from typing import IO

from stacfs.errors import StacError
from stacfs.net.bare import bare


def pour(chunks: Iterable[bytes], url: str, sink: IO[bytes], limit: int) -> int:
    """Write ``chunks`` to ``sink`` and return the number of bytes written.

    Args:
        chunks: The object content.
        url: The object URL, for the error message.
        sink: The open binary file.
        limit: The largest total accepted.

    Returns:
        The number of bytes written.

    Raises:
        StacError: ``EIO`` as soon as the total passes ``limit``.
    """
    total = 0
    for chunk in chunks:
        total += len(chunk)
        if total > limit:
            raise StacError(EIO, f"{bare(url)}: larger than {limit} bytes")
        _ = sink.write(chunk)
    return total
