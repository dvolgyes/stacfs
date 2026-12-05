"""The private directory of one mount, under a lock (D35)."""

import fcntl
import os
import secrets
import shutil
from collections.abc import Callable
from pathlib import Path

_LOCK = "lock"


class Workdir:
    """``{root}/mounts/{m}/`` with ``spool/`` and ``zips/``, locked while the mount runs.

    :ivar path: The directory of this mount.
    :ivar _fd: The open lock file, held with an exclusive ``flock``.
    """

    path: Path
    _fd: int

    def __init__(self, root: Path) -> None:
        """Create and lock a new directory with a random name and mode ``0700``.

        Args:
            root: The checked cache directory.
        """
        mounts = root / "mounts"
        mounts.mkdir(mode=0o700, exist_ok=True)
        self.path = mounts / secrets.token_hex(8)
        self.path.mkdir(mode=0o700)
        self._fd = os.open(
            self.path / _LOCK, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600
        )
        fcntl.flock(self._fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for name in ("spool", "zips"):
            (self.path / name).mkdir(mode=0o700)

    def sweep(self) -> tuple[Path, ...]:
        """Remove the directories of other mounts whose lock is free.

        A mount that ended without unmount left its directory; a running
        mount holds its lock, so its directory stays. A directory without a
        lock file may be a mount that is starting, so it stays too.

        Returns:
            The removed directories.
        """
        removed = []
        for other in sorted(self.path.parent.iterdir()):
            if other != self.path and _orphan(other):
                shutil.rmtree(other, onexc=_gone)
                removed.append(other)
        return tuple(removed)

    def close(self) -> None:
        """Remove the directory and release the lock."""
        shutil.rmtree(self.path)
        os.close(self._fd)


def _orphan(path: Path) -> bool:
    if path.is_symlink() or not path.is_dir():
        return False
    try:
        fd = os.open(path / _LOCK, os.O_RDWR | os.O_NOFOLLOW)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    finally:
        os.close(fd)
    return True


def _gone(_: Callable[..., object], __: str, exc: BaseException) -> None:
    if not isinstance(exc, FileNotFoundError):
        raise exc
