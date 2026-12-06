"""The disk spool: whole objects of servers that ignore ranges (§8.2, §13)."""

import secrets
import threading
from collections.abc import Callable, Iterable
from errno import EIO
from pathlib import Path

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.pour import pour
from stacfs.net.sink import Sink
from stacfs.net.window import Window

type Download = Callable[[str, Sink, int], int]

_PART = ".part"


class Spool:
    """Whole objects as files in one directory, least recently used first out.

    A file is written under a ``.part`` name and renamed when complete, so
    no read sees a partial object. A file that leaves the cache is removed;
    a reader that already opened it keeps reading it.

    :ivar _dir: The spool directory of the mount.
    :ivar _largest: The largest object accepted.
    :ivar _memo: URL to its file.
    :ivar _lock: Makes adding a file and removing evicted files one step.
    """

    _dir: Path
    _largest: int
    _memo: Memo[str, Path]
    _lock: threading.Lock

    def __init__(self, path: Path, *, size: int, largest: int) -> None:
        """Create a spool over an empty directory.

        Args:
            path: The spool directory.
            size: The most bytes kept; the newest object stays even when larger.
            largest: The largest object accepted.
        """
        self._dir = path
        self._largest = largest
        self._memo = Memo(Bound(weight=size), weigh=lambda p: p.stat().st_size)
        self._lock = threading.Lock()

    def read(self, url: str, window: Window, download: Download) -> bytes:
        """Return the bytes of ``window``; the first read downloads the object.

        Args:
            url: The object URL.
            window: The bytes to read; cut at the object end.
            download: Writes the whole object at a URL to a sink, up to a limit.

        Returns:
            The bytes.
        """
        while True:
            path = self._memo.get(url, lambda: self._load(url, download))
            try:
                with path.open("rb") as f:
                    f.seek(window.start)
                    return f.read(window.stop - window.start)
            except FileNotFoundError:
                self._memo.drop(url)

    def size(self, url: str, download: Download) -> int:
        """Return the size of the object; downloads it when not spooled.

        Args:
            url: The object URL.
            download: Writes the whole object at a URL to a sink, up to a limit.

        Returns:
            The size in bytes.
        """
        while True:
            path = self._memo.get(url, lambda: self._load(url, download))
            try:
                return path.stat().st_size
            except FileNotFoundError:
                self._memo.drop(url)

    def fill(self, url: str, chunks: Iterable[bytes], declared: int | None) -> None:
        """Store a whole body that a request got without asking for it.

        Nothing is read when the object is spooled or being spooled already.

        Args:
            url: The object URL.
            chunks: The body.
            declared: The length that the reply states, if any.

        Raises:
            StacError: ``EIO`` when the body is larger than the largest object
                accepted; nothing is read when ``declared`` says so.
        """
        if declared is not None and declared > self._largest:
            raise StacError(EIO, f"{bare(url)}: larger than {self._largest} bytes")
        _ = self._memo.get(
            url,
            lambda: self._write(
                url, lambda sink: pour(chunks, url, sink, self._largest)
            ),
        )

    def _load(self, url: str, download: Download) -> Path:
        return self._write(url, lambda sink: download(url, sink, self._largest))

    def _write(self, url: str, fill: Callable[[Sink], int]) -> Path:
        name = secrets.token_hex(8)
        part = self._dir / f"{name}{_PART}"
        try:
            with part.open("xb") as sink:
                _ = fill(sink.write)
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
