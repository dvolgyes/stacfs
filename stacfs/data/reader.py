"""Reads of asset data files: size, strategy, bytes (§8.2, §8.3)."""

import time
from collections.abc import Callable, Iterable
from typing import Literal

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.data.blocks import Blocks
from stacfs.data.cached import cached
from stacfs.data.pool import Job
from stacfs.data.prefetch import Prefetch
from stacfs.data.remote import Remote
from stacfs.data.sizes import Sizes
from stacfs.data.spool import Spool
from stacfs.data.tiles import Tiles
from stacfs.net.window import Window

type Access = Literal["range", "spool"]


class Reader:
    """The bytes of remote objects through the block cache or the spool.

    The strategy of a URL is found on its first read: a server that answers
    a Range request with the range gives ``range``; one that ignores or
    refuses ranges gives ``spool``.

    :ivar _remote: Sends the requests.
    :ivar _blocks: The block cache.
    :ivar _spool: The disk spool.
    :ivar _sizes: The object sizes.
    :ivar _access: URL to its strategy.
    :ivar _ahead: Fetches ahead in the background for sequential reads.
    :ivar _tiles: URL to the tiles of its TIFF head, once its first block is cached.
    """

    _remote: Remote
    _blocks: Blocks
    _spool: Spool
    _sizes: Sizes
    _access: Memo[str, Access]
    _ahead: Prefetch
    _tiles: Memo[str, Tiles]

    def __init__(
        self,
        remote: Remote,
        blocks: Blocks,
        spool: Spool,
        *,
        ttl: float,
        failed: float = 60.0,
        workers: int = 16,
        clock: Callable[[], float] = time.monotonic,
        run: Callable[[Job], None] | None = None,
    ) -> None:
        """Create a reader.

        Args:
            remote: Sends the requests.
            blocks: The block cache.
            spool: The disk spool.
            ttl: Seconds a size or a strategy stays known.
            failed: Seconds a failed size request other than ``ENOENT``
                stays known.
            workers: The most sibling size requests at once.
            clock: Monotonic seconds, for the lifetimes and prefetch.
            run: Starts a prefetch job in the background; ``None`` turns
                prefetch off.
        """
        self._remote = remote
        self._blocks = blocks
        self._spool = spool
        self._access = Memo(Bound(ttl=ttl, items=65536), clock=clock)
        self._sizes = Sizes(
            remote,
            spool,
            lambda url: self._access.put(url, "spool"),
            ttl=ttl,
            failed=failed,
            workers=workers,
            clock=clock,
        )
        self._ahead = Prefetch(blocks, remote, run, clock=clock)
        self._tiles = Memo(Bound(ttl=ttl, items=1024), clock=clock)

    def size(
        self,
        url: str,
        declared: object,
        *,
        siblings: Callable[[], Iterable[str]] = tuple,
    ) -> int:
        """Return the object size: ``file:size``, else HEAD, else the spool.

        An object that does not exist stays absent for the size TTL, and
        another failure stays for the failure TTL, so each later lookup of
        it in that time sends no request.

        Args:
            url: The object URL.
            declared: The asset's ``file:size``; used when a positive integer.
            siblings: Gives the URLs that this size request marks, or
                measures in the background when ``url`` is marked (§8.3).

        Returns:
            The size in bytes.
        """
        return self._sizes.size(url, declared, siblings=siblings)

    def known(self, url: str, declared: object) -> int | None:
        """Return the size that :meth:`size` gives without a request, else ``None``.

        Args:
            url: The object URL.
            declared: The asset's ``file:size``; used when a positive integer.

        Returns:
            The size in bytes, or ``None`` when only a request can tell.
        """
        return self._sizes.known(url, declared)

    def close(self) -> None:
        """Drop the waiting sibling size requests."""
        self._sizes.close()

    def opened(self, handle: int, url: str) -> None:
        """Record that the file handle ``handle`` reads ``url``, for prefetch."""
        self._ahead.opened(handle, url)

    def release(self, handle: int) -> None:
        """Forget a closed file handle; prefetch of its URL stops when no handle reads it."""
        self._ahead.release(handle)

    def strategy(self, url: str) -> Access | None:
        """Return the strategy of ``url`` when a read found it, else ``None``."""
        found = self._access.find(url)
        return found[0] if found else None

    def access(self, url: str, total: int) -> Access:
        """Return the strategy of ``url``; finds it with a read of the first block.

        Args:
            url: The object URL.
            total: The object size.

        Returns:
            ``range`` or ``spool``.
        """
        if total > 0:
            _ = self.read(url, 0, 1, total)
        found = self._access.find(url)
        return found[0] if found else "range"

    def read(
        self,
        url: str,
        offset: int,
        length: int,
        total: int,
        *,
        handle: int | None = None,
    ) -> bytes:
        """Return up to ``length`` bytes at ``offset``, cut at ``total``.

        Args:
            url: The object URL.
            offset: The first byte.
            length: The most bytes.
            total: The object size.
            handle: The open file that reads, for prefetch; ``None`` starts
                no prefetch.

        Returns:
            The bytes; empty at or past the end.
        """
        stop = min(offset + length, total)
        if offset >= stop:
            return b""
        window = Window(offset, stop)
        found = self._access.find(url)
        known = found[0] if found else None
        if known != "spool":
            tiled = self._tiled(url).around(window, total)
            cover = window if tiled is None else tiled[0]
            data = cached(
                self._blocks, url, cover, total, lambda w: self._remote.read(url, w)
            )
            if data is not None and known is None:
                self._access.put(url, "range")
            if data is not None:
                self._ahead.follow(
                    url,
                    handle,
                    window,
                    total,
                    tiles=None if tiled is None else tiled[1],
                )
                return data[offset - cover.start : stop - cover.start]
            self._access.put(url, "spool")
        return self._spool.read(url, window, self._remote.download)

    def _tiled(self, url: str) -> Tiles:
        found = self._tiles.find(url)
        if found:
            return found[0]
        head = self._blocks.memo.find((url, 0))
        if head is None:
            return Tiles()
        tiles = Tiles.parse(head[0])
        self._tiles.put(url, tiles)
        return tiles
