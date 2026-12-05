"""``rmdir`` of a written-form query directory (§6.3)."""

from errno import ENOENT, EROFS
from pathlib import PurePosixPath

from stacfs.errors import StacError
from stacfs.nodes.mount import Mount
from stacfs.query.segment import Segment


def rmdir(mount: Mount, path: str) -> None:
    """Remove the written-form query directory ``path`` and those below it.

    Args:
        mount: The mount state.
        path: An absolute path inside the mount.

    Raises:
        StacError: ``EROFS`` for any other directory; ``ENOENT`` for a
            written-form directory that is not registered.
    """
    raw = PurePosixPath(path).parts[1:]
    if not raw or not Segment.written(raw[-1]):
        raise StacError(EROFS, "")
    if not mount.queries.remove(raw):
        raise StacError(ENOENT, "")
