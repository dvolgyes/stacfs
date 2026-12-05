"""Cached listings of product trees (§8.7)."""

from collections.abc import Callable, Mapping
from errno import EIO
from functools import partial

from stacfs.backends.cached import OBJECTS
from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.products.listing import Listing
from stacfs.products.parse import parse
from stacfs.products.url import url

type Lister = Callable[[str, tuple[str, ...]], Listing]


def tree(fetch: Callable[[str], Mapping[str, object]], *, ttl: float) -> Lister:
    """Return a loader of the ``Nodes`` listings of product trees.

    The loader takes a checked product UUID and the names of a directory
    below the product root. It sends one request on a cache miss and keeps
    the listing for ``ttl`` seconds; a failure is not cached and raises
    ``StacError`` (``EIO`` when the answer is not a listing).

    Args:
        fetch: Loads a JSON object; it must send no credential.
        ttl: Seconds a listing stays cached.

    Returns:
        The loader.
    """
    memo: Memo[tuple[str, ...], Listing] = Memo(Bound(ttl=ttl, items=OBJECTS))
    return lambda uuid, names: memo.get(
        (uuid, *names), partial(_load, fetch, uuid, names)
    )


def _load(
    fetch: Callable[[str], Mapping[str, object]], uuid: str, names: tuple[str, ...]
) -> Listing:
    found = parse(fetch(url(uuid, names, "Nodes")))
    if isinstance(found, Invalid):
        raise StacError(EIO, found.reason)
    return found
