"""Object-store reads relayed to fsspec with configured options (§9.4)."""

from collections.abc import Callable, Generator, Iterator
from contextlib import contextmanager
from errno import EACCES, EIO, ENOENT
from typing import IO

import fsspec
from fsspec.spec import AbstractFileSystem

from stacfs.auth.storage import Storage
from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.pour import pour
from stacfs.net.window import Window

_CHUNK = 1 << 20


class Relay:
    """One fsspec filesystem per ``Storage`` credential.

    The filesystem's backend (s3fs, gcsfs, adlfs) owns signing, credential
    chains, and retries. Its errors become errnos without their text,
    which can hold the URL with secrets.

    :ivar _systems: ``id`` of a ``Storage`` to its filesystem.
    """

    _systems: Memo[int, AbstractFileSystem]

    def __init__(self) -> None:
        """Create the relay; filesystems are created on first use."""
        self._systems = Memo(Bound())

    def read(
        self, url: str, store: Storage, window: Window | None, limit: int
    ) -> bytes:
        """Return ``window`` of the object, or all of it up to ``limit`` bytes.

        Args:
            url: The object URL.
            store: The credential of the URL.
            window: The bytes to read, or ``None`` for the whole object.
            limit: The largest result accepted.

        Returns:
            The bytes.

        Raises:
            StacError: When the object is missing, refused, or larger than ``limit``.
        """
        fs = self._system(url, store)
        with _errors(url):
            if window is None and fs.size(url) > limit:
                raise StacError(EIO, f"{bare(url)}: larger than {limit} bytes")
            data = fs.cat_file(url, *((window.start, window.stop) if window else ()))
        if not isinstance(data, bytes) or len(data) > limit:
            raise StacError(EIO, f"{bare(url)}: not bytes within {limit}")
        return data

    def download(self, url: str, store: Storage, sink: IO[bytes], limit: int) -> int:
        """Copy the whole object to ``sink`` in chunks; return its size.

        A missing, refused, or too large object raises ``StacError``.

        Args:
            url: The object URL.
            store: The credential of the URL.
            sink: The open binary file to write.
            limit: The largest object accepted.

        Returns:
            The number of bytes written.
        """
        fs = self._system(url, store)
        with _errors(url), fs.open(url, "rb") as src:
            return pour(_chunks(src.read, url), url, sink, limit)

    def size(self, url: str, store: Storage) -> int | None:
        """Return the object size, or ``None`` when the store gives none.

        Args:
            url: The object URL.
            store: The credential of the URL.

        Returns:
            The size in bytes, or ``None``.
        """
        fs = self._system(url, store)
        with _errors(url):
            size = fs.size(url)
        return size if isinstance(size, int) and size > 0 else None

    def _system(self, url: str, store: Storage) -> AbstractFileSystem:
        protocol = url.partition("://")[0]
        return self._systems.get(
            id(store), lambda: fsspec.filesystem(protocol, **dict(store.options))
        )


@contextmanager
def _errors(url: str) -> Generator[None]:
    try:
        yield
    except FileNotFoundError:
        raise StacError(ENOENT, f"{bare(url)}: not found") from None
    except PermissionError:
        raise StacError(EACCES, f"{bare(url)}: access refused") from None
    except OSError as exc:
        raise StacError(EIO, f"{bare(url)}: {type(exc).__name__}") from None


def _chunks(read: Callable[[int], object], url: str) -> Iterator[bytes]:
    while chunk := read(_CHUNK):
        if not isinstance(chunk, bytes):
            raise StacError(EIO, f"{bare(url)}: not bytes")
        yield chunk
