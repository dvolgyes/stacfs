"""Reads of asset data files: size, strategy, bytes (§8.2, §8.3)."""

import time
from collections.abc import Callable
from errno import ENOENT
from typing import Literal

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.data.ahead import Stream
from stacfs.data.blocks import Blocks
from stacfs.data.cached import cached
from stacfs.data.remote import Remote
from stacfs.data.spool import Spool
from stacfs.errors import StacError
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
    :ivar _sizes: URL to the size from the server or the spool, or to the
        error that said the object does not exist.
    :ivar _failed: URL to the other error of its last size request.
    :ivar _access: URL to its strategy.
    :ivar _streams: URL to the window of its last read, for read-ahead.
    """

    _remote: Remote
    _blocks: Blocks
    _spool: Spool
    _sizes: Memo[str, int | StacError]
    _failed: Memo[str, StacError]
    _access: Memo[str, Access]
    _streams: Memo[str, Stream]

    def __init__(
        self,
        remote: Remote,
        blocks: Blocks,
        spool: Spool,
        *,
        ttl: float,
        failed: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create a reader.

        Args:
            remote: Sends the requests.
            blocks: The block cache.
            spool: The disk spool.
            ttl: Seconds a size or a strategy stays known.
            failed: Seconds a failed size request other than ``ENOENT``
                stays known.
            clock: Monotonic seconds, for the lifetimes.
        """
        self._remote = remote
        self._blocks = blocks
        self._spool = spool
        self._sizes = Memo(Bound(ttl=ttl, items=65536), clock=clock)
        self._failed = Memo(Bound(ttl=failed, items=4096), clock=clock)
        self._access = Memo(Bound(ttl=ttl, items=65536), clock=clock)
        self._streams = Memo(Bound(ttl=ttl, items=1024), clock=clock)

    def size(self, url: str, declared: object) -> int:
        """Return the object size: ``file:size``, else HEAD, else the spool.

        An object that does not exist stays absent for the size TTL, and
        another failure stays for the failure TTL, so each later lookup of
        it in that time sends no request.

        Args:
            url: The object URL.
            declared: The asset's ``file:size``; used when a positive integer.

        Returns:
            The size in bytes.

        Raises:
            StacError: ``ENOENT`` when the object does not exist; other
                failures of the request.
        """
        found = self.known(url, declared)
        if found is not None:
            return found
        held = self._sizes.get(url, lambda: self._measure(url))
        if isinstance(held, StacError):
            raise StacError(held.code, held.message, status=held.status)
        return held

    def known(self, url: str, declared: object) -> int | None:
        """Return the size that :meth:`size` gives without a request, else ``None``.

        Args:
            url: The object URL.
            declared: The asset's ``file:size``; used when a positive integer.

        Returns:
            The size in bytes, or ``None`` when only a request can tell.
        """
        if (
            isinstance(declared, int)
            and not isinstance(declared, bool)
            and declared > 0
        ):
            return declared
        found = self._sizes.find(url)
        return found[0] if found and isinstance(found[0], int) else None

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

    def read(self, url: str, offset: int, length: int, total: int) -> bytes:
        """Return up to ``length`` bytes at ``offset``, cut at ``total``.

        Args:
            url: The object URL.
            offset: The first byte.
            length: The most bytes.
            total: The object size.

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
            last = self._streams.find(url)
            fetch, stream = (
                last[0].follow(window, total) if last else (window, Stream(window))
            )
            self._streams.put(url, stream)
            data = cached(
                self._blocks, url, fetch, total, lambda w: self._remote.read(url, w)
            )
            if data is not None and known is None:
                self._access.put(url, "range")
            if data is not None:
                return data[: stop - offset]
            self._access.put(url, "spool")
        return self._spool.read(url, window)

    def _measure(self, url: str) -> int | StacError:
        failed = self._failed.find(url)
        if failed is not None:
            raise _copy(failed[0])
        try:
            found = self._remote.size(url)
        except StacError as exc:
            if exc.code == ENOENT:
                return _copy(exc)
            self._failed.put(url, _copy(exc))
            raise
        if not found.ranged:
            self._access.put(url, "spool")
        return found.size if found.size is not None else self._spool.size(url)


def _copy(exc: StacError) -> StacError:
    return StacError(exc.code, exc.message, status=exc.status)
