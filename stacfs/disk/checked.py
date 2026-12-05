"""The checks of the cache directory before a mount uses it (D35)."""

import os
from pathlib import Path

from stacfs.invalid import Invalid


def checked(root: Path, mountpoint: Path) -> Invalid | None:
    """Create ``root`` with mode ``0700`` when missing, then check it.

    Args:
        root: The cache directory.
        mountpoint: The mount point; ``root`` must not be inside it.

    Returns:
        Why the mount is refused, or ``None``.
    """
    if root.resolve().is_relative_to(mountpoint.resolve()):
        return Invalid(f"cache directory {root} is inside the mount point")
    if not root.is_symlink() and not root.exists():
        root.mkdir(mode=0o700, parents=True)
    info = root.lstat()
    if root.is_symlink():
        return Invalid(f"cache directory {root} is a symlink")
    if not root.is_dir():
        return Invalid(f"cache directory {root} is not a directory")
    if info.st_uid != os.getuid():
        return Invalid(f"cache directory {root} is owned by another user")
    return None
