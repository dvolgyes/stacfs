"""The disk spool: whole objects of servers that ignore ranges (§8.2, §13)."""

import secrets
import threading
from pathlib import Path

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.data.remote import Remote
from stacfs.net.window import Window

_PART = ".part"


class Spool:
    """Whole objects as files in one directory, least recently used first out.

    A file is written under a ``.part`` name and renamed when complete, so
    no read sees a partial object. A file that leaves the cache is removed;
    a reader that already opened it keeps reading it.

    :ivar _dir: The spool directory of the mount.
    :ivar _remote: Downloads objects.
    :ivar _largest: The largest object accepted.
    :ivar _memo: URL to its file.
    :ivar _lock: Makes adding a file and removing evicted files one step.
    """

    _dir: Path
    _remote: Remote
    _largest: int
    _memo: Memo[str, Path]
    _lock: threading.Lock

    def __init__(self, path: Path, remote: Remote, *, size: int, largest: int) -> None:
        """Create a spool over an empty directory.

        Args:
            path: The spool directory.
            remote: Downloads objects.
            size: The most bytes kept; the newest object stays even when larger.
            largest: The largest object accepted.
        """
        self._dir = path
        self._remote = remote
        self._largest = largest
        self._memo = Memo(Bound(weight=size), weigh=lambda p: p.stat().st_size)
        self._lock = threading.Lock()

    def read(self, url: str, window: Window) -> bytes:
        """Return the bytes of ``window``; the first read downloads the object.

        Args:
            url: The object URL.
            window: The bytes to read; cut at the object end.

        Returns:
            The bytes.
        """
        while True:
            path = self._memo.get(url, lambda: self._load(url))
            try:
                with path.open("rb") as f:
                    f.seek(window.start)
                    return f.read(window.stop - window.start)
            except FileNotFoundError:
                self._memo.drop(url)

    def size(self, url: str) -> int:
        """Return the size of the object; downloads it when not spooled.

        Args:
            url: The object URL.

        Returns:
            The size in bytes.
        """
        while True:
            path = self._memo.get(url, lambda: self._load(url))
            try:
                return path.stat().st_size
            except FileNotFoundError:
                self._memo.drop(url)

    def _load(self, url: str) -> Path:
        name = secrets.token_hex(8)
        part = self._dir / f"{name}{_PART}"
        try:
            with part.open("xb") as sink:
                self._remote.download(url, sink.write, self._largest)
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        with self._lock:
            path = part.rename(self._dir / name)
            self._memo.put(url, path)
            kept = set(self._memo.values())
            for old in self._dir.iterdir():
                if old.suffix != _PART and old not in kept:
                    old.unlink(missing_ok=True)
        return path
