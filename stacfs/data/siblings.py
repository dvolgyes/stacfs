"""The other data files of an item: when they are measured, and by which listing (§8.3)."""

import time
from collections.abc import Callable, Iterable
from functools import partial
from io import BytesIO

from loguru import logger

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.data.remote import Remote
from stacfs.errors import StacError
from stacfs.net.listed import sizes
from stacfs.net.listing import LIMIT, Listing
from stacfs.net.listings import listings

NEAR = 5.0


class Siblings:
    """Marks of the data files of an item, and the object listings that measure them.

    A size request marks the other data files of its item for :data:`NEAR`
    seconds; a size request of a marked file measures them. One object
    listing per store gives the sizes of the files it holds, and concurrent
    requests join it. A listing that fails is not sent again to its
    container or bucket for ``ttl`` seconds.

    :ivar _remote: Sends the listings.
    :ivar _near: The marked files.
    :ivar _lists: Listing URL to the sizes that it gave.
    :ivar _refused: The containers and buckets whose listing failed.
    """

    _remote: Remote
    _near: Memo[str, bool]
    _lists: Memo[str, dict[str, int]]
    _refused: Memo[str, bool]

    def __init__(
        self,
        remote: Remote,
        *,
        ttl: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """Create empty marks.

        Args:
            remote: Sends the listings.
            ttl: Seconds a failed listing stays known.
            clock: Monotonic seconds, for the lifetimes.
        """
        self._remote = remote
        self._near = Memo(Bound(ttl=NEAR, items=4096), clock=clock)
        self._lists = Memo(Bound(ttl=NEAR, items=64), clock=clock)
        self._refused = Memo(Bound(ttl=ttl, items=4096), clock=clock)

    def marked(self, url: str) -> bool:
        """Return whether a size request of a sibling marked ``url``."""
        return self._near.find(url) is not None

    def mark(self, urls: Iterable[str]) -> None:
        """Mark ``urls`` for :data:`NEAR` seconds."""
        for url in urls:
            self._near.put(url, True)

    def sizes(self, urls: Iterable[str]) -> dict[str, int]:
        """Return the sizes of ``urls`` that object listings give.

        Args:
            urls: The data files of one item.

        Returns:
            URL to size; a URL that no listing names is left out.
        """
        found: dict[str, int] = {}
        for listing in listings(urls):
            if self._refused.find(listing.root) is None:
                listed = self._lists.get(listing.url, partial(self._list, listing))
                found |= {
                    url: listed[name]
                    for name, url in listing.names.items()
                    if name in listed
                }
        return found

    def _list(self, listing: Listing) -> dict[str, int]:
        body = BytesIO()
        try:
            _ = self._remote.download(listing.url, body.write, LIMIT)
            return sizes(body.getvalue())
        except StacError as exc:
            logger.debug("object listing of {} failed: {}", listing.root, exc)
            self._refused.put(listing.root, True)
            return {}
