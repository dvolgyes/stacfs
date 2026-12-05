"""Reading the local root document of a mapped provider (§3.1, D26)."""

from errno import EIO, ENOENT
from pathlib import Path

from stacfs.backends.doc import Doc
from stacfs.errors import StacError
from stacfs.strict import loads


def local(path: Path, limit: int) -> Doc:
    """Return the JSON object in the file ``path``.

    Only the root document of a provider is read from disk; the user named
    it. Hrefs in it never cause further local reads (§9.3).

    Args:
        path: The absolute file path.
        limit: Most bytes read.

    Returns:
        The decoded object.

    Raises:
        StacError: ``ENOENT`` when the file cannot be read, ``EIO`` when it is
            too large or not a JSON object.
    """
    try:
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
    except OSError as err:
        raise StacError(ENOENT, f"{path}: {err.strerror}") from None
    if len(data) > limit:
        raise StacError(EIO, f"{path}: more than {limit} bytes")
    try:
        value = loads(data)
    except ValueError:
        raise StacError(EIO, f"{path}: not JSON") from None
    if not isinstance(value, dict):
        raise StacError(EIO, f"{path}: JSON that is not an object")
    return value
