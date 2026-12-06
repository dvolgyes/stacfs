"""Sizes of remote objects, measured once and remembered (§8.3)."""

import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from errno import ENOENT

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.data.remote import Remote
from stacfs.data.siblings import Siblings
from stacfs.data.spool import Spool
from stacfs.errors import StacError


class Sizes:
    """Object sizes from ``file:size``, a request, or the spool.

    A size request of an object marks its siblings (:class:`Siblings`). A
    size request of a marked object also measures its other siblings: one
    object listing gives the sizes it can, and the rest are measured in the
    background, so that a walk of a directory waits for about two round
    trips, not for one per entry, while one ``stat`` sends one request. A
    later lookup of a sibling joins its request.

    :ivar _remote: Sends the size requests.
    :ivar _spool: Measures an object when no reply states its size.
    :ivar _unranged: Receives the URL of an object without range support.
    :ivar _held: URL to its size, or to the error that said it does not exist.
    :ivar _failed: URL to the other error of its last size request.
    :ivar _siblings: The marked siblings, and their object listings.
    :ivar _pool: Measures siblings in the background.
    """

    _remote: Remote
    _spool: Spool
    _unranged: Callable[[str], None]
    _held: Memo[str, int | StacError]
    _failed: Memo[str, StacError]
    _siblings: Siblings
    _pool: ThreadPoolExecutor

    def __init__(
        self,
        remote: Remote,
        spool: Spool,
        unranged: Callable[[str], None],
        *,
        ttl: float,
        failed: float,
        workers: int,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create the size cache.

        Args:
            remote: Sends the size requests.
            spool: Measures an object when no reply states its size.
            unranged: Receives the URL of an object without range support.
            ttl: Seconds a size stays known.
            failed: Seconds a failure other than ``ENOENT`` stays known.
            workers: The most sibling requests at once.
            clock: Monotonic seconds, for the lifetimes.
        """
        self._remote = remote
        self._spool = spool
        self._unranged = unranged
        self._held = Memo(Bound(ttl=ttl, items=65536), clock=clock)
        self._failed = Memo(Bound(ttl=failed, items=4096), clock=clock)
        self._siblings = Siblings(remote, ttl=ttl, clock=clock)
        self._pool = ThreadPoolExecutor(workers, thread_name_prefix="stacfs-size")

    def size(
        self,
        url: str,
        declared: object,
        *,
        siblings: Callable[[], Iterable[str]] = tuple,
    ) -> int:
        """Return the object size: ``file:size``, else a request, else the spool.

        Args:
            url: The object URL.
            declared: The asset's ``file:size``; used when a positive integer.
            siblings: Gives the URLs that this size request marks, or
                measures in the background when ``url`` is marked.

        Returns:
            The size in bytes.

        Raises:
            StacError: ``ENOENT`` when the object does not exist; other
                failures of the request.
        """
        found = self.known(url, declared)
        if found is not None:
            return found
        held = self._held.get(url, lambda: self._load(url, siblings))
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
        found = self._held.find(url)
        return found[0] if found and isinstance(found[0], int) else None

    def close(self) -> None:
        """Drop the waiting sibling requests; closing the client ends the running ones."""
        self._pool.shutdown(wait=False, cancel_futures=True)

    def _load(self, url: str, siblings: Callable[[], Iterable[str]]) -> int | StacError:
        others = tuple(o for o in dict.fromkeys(siblings()) if o != url)
        unknown = [
            o for o in others if not self._held.find(o) and not self._failed.find(o)
        ]
        if not self._siblings.marked(url):
            self._siblings.mark(unknown)
            return self._measure(url)
        found = self._siblings.sizes((url, *others))
        for other in unknown:
            if other in found:
                self._held.put(other, found[other])
            else:
                _ = self._pool.submit(self.size, other, None)
        return found[url] if url in found else self._measure(url)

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
            self._unranged(url)
        if found.size is not None:
            return found.size
        return self._spool.size(url, self._remote.download)


def _copy(exc: StacError) -> StacError:
    return StacError(exc.code, exc.message, status=exc.status)
