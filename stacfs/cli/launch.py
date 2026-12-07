"""The FUSE mount with the kernel options of §10 and §11."""

from pathlib import Path, PurePosixPath

from stacfs._vendor.mfusepy import FUSE, fuse_fi_p
from stacfs.fs.stacfs import Stacfs
from stacfs.paths.reserved import STATUS


class _Direct(FUSE):
    """Opens ``/{p}/status.jsonl`` with ``direct_io``.

    The file grows while the kernel keeps its old size, so its reads skip
    the page cache (§12).
    """

    def open(self, path: bytes, fip: fuse_fi_p) -> int:
        """Open as mfusepy does, then mark a provider status file."""
        found = super().open(path, fip)
        parts = PurePosixPath(path.decode(self.encoding, self.errors)).parts
        if len(parts) == 3 and parts[2] == STATUS:
            fip.contents.direct_io = 1
        return found


def launch(ops: Stacfs, mountpoint: Path, *, foreground: bool, debug: bool) -> None:
    """Mount ``ops`` at ``mountpoint`` and serve until unmount.

    The mount is not read-only for the kernel, because the query surface
    accepts writes (D3); every other mutation returns ``EROFS``. Inode
    numbers come from ``getattr`` (``use_ino``), and the kernel keeps
    entries and attributes for 10 seconds and misses for 1 second (§11);
    the provider status files skip the page cache (§12).

    Args:
        ops: The FUSE operations.
        mountpoint: An empty directory.
        foreground: Whether to stay in the foreground.
        debug: Whether libfuse prints each request.
    """
    _Direct(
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
