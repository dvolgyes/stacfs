"""The written-form query directory of a ``filter.json`` path (§6.3)."""

from pathlib import PurePosixPath

from stacfs.query.segment import Segment


def filterdir(path: str) -> tuple[str, ...] | None:
    """Return the segments of the directory when ``path`` is its ``filter.json``.

    Args:
        path: An absolute path inside the mount.

    Returns:
        The directory segments, or ``None`` when ``path`` is not the
        ``filter.json`` of a written-form query directory.
    """
    raw = PurePosixPath(path).parts[1:]
    if len(raw) < 2 or raw[-1] != "filter.json" or not Segment.written(raw[-2]):
        return None
    return raw[:-1]
