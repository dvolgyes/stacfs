"""The zip products of a mount: member trees and member bytes (§8.7, D34)."""

from collections.abc import Callable
from errno import EIO
from functools import partial

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.net.window import Window
from stacfs.zips.arrange import arrange
from stacfs.zips.cache import ZipCache
from stacfs.zips.central import central
from stacfs.zips.hold import Hold
from stacfs.zips.layout import Layout
from stacfs.zips.member import Member

type Read = Callable[[str, Window], bytes | None]

TREES = 256


class Unzip:
    """Member trees from central directories, member bytes from the zip cache.

    :ivar _read: Returns a window of a URL; ``None`` when the server ignores ranges.
    :ivar _trees: Zip URL and size to its member tree.
    :ivar _cache: Extracts and serves members.
    """

    _read: Read
    _trees: Memo[tuple[str, int], Layout]
    _cache: ZipCache

    def __init__(self, read: Read, cache: ZipCache, *, ttl: float) -> None:
        """Create the zip products.

        Args:
            read: Returns a window of a URL; ``None`` when the server ignores ranges.
            cache: Extracts and serves members.
            ttl: Seconds a member tree stays cached (the catalog TTL).
        """
        self._read, self._cache = read, cache
        self._trees = Memo(Bound(ttl=ttl, items=TREES))

    def layout(self, url: str, total: int) -> Layout:
        """Return the member tree of a zip; a miss reads its central directory.

        Another ``total`` for the same URL is another zip.

        Args:
            url: The zip URL.
            total: The zip size.

        Returns:
            The member tree.
        """
        return self._trees.get((url, total), partial(_load, self._read, url, total))

    def hold(self, url: str, total: int, member: Member, *, label: str) -> Hold:
        """Open a member; see ``ZipCache.hold``.

        Args:
            url: The zip URL.
            total: The zip size.
            member: A file member of the zip.
            label: Names the member in the errors of its reads.

        Returns:
            The handle state.
        """
        return self._cache.hold(
            url, total, self.layout(url, total), member, label=label
        )

    def read(self, hold: Hold, offset: int, size: int) -> bytes:
        """Return bytes of an open member; see ``ZipCache.read``.

        Args:
            hold: The handle state.
            offset: The first byte.
            size: Most bytes.

        Returns:
            The bytes.
        """
        return self._cache.read(hold, offset, size)

    def release(self, hold: Hold) -> None:
        """Close an open member; see ``ZipCache.release``.

        Args:
            hold: The handle state.
        """
        self._cache.release(hold)

    def close(self) -> None:
        """Drop every zip of the zip cache."""
        self._cache.close()


def _load(read: Read, url: str, total: int) -> Layout:
    found = central(partial(_window, read, url), total)
    if isinstance(found, Invalid):
        raise StacError(EIO, found.reason)
    return arrange(found)


def _window(read: Read, url: str, window: Window) -> bytes:
    found = read(url, window)
    if found is None:
        raise StacError(EIO, "the server ignores range requests")
    return found
