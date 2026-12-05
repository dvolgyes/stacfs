"""The FUSE mount with the kernel options of §10 and §11."""

from pathlib import Path

from stacfs._vendor.mfusepy import FUSE
from stacfs.fs.stacfs import Stacfs


def launch(ops: Stacfs, mountpoint: Path, *, foreground: bool, debug: bool) -> None:
    """Mount ``ops`` at ``mountpoint`` and serve until unmount.

    The mount is not read-only for the kernel, because the query surface
    accepts writes (D3); every other mutation returns ``EROFS``. Inode
    numbers come from ``getattr`` (``use_ino``), and the kernel keeps
    entries and attributes for 10 seconds and misses for 1 second (§11).

    Args:
        ops: The FUSE operations.
        mountpoint: An empty directory.
        foreground: Whether to stay in the foreground.
        debug: Whether libfuse prints each request.
    """
    FUSE(
        ops,
        str(mountpoint),
        foreground=foreground,
        debug=debug,
        fsname="stacfs",
        subtype="stacfs",
        use_ino=True,
        auto_cache=True,
        entry_timeout=10,
        attr_timeout=10,
        negative_timeout=1,
    )
