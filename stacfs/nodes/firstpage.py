"""The item IDs that a collection directory lists (§4.3, §5.6)."""

from errno import EIO

from stacfs.backends.protocol import Backend
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.query.bounds import Bounds
from stacfs.query.model import Query


def firstpage(backend: Backend, cid: str) -> list[str]:
    """Return the item IDs of page 1 of the collection's default result set.

    Args:
        backend: The source of the collection.
        cid: The collection ID.

    Returns:
        The item IDs, in server order.

    Raises:
        StacError: ``EIO`` when the source cannot list the collection.
    """
    page = backend.search(Query(Bounds(collections=frozenset({cid}))), None)
    if isinstance(page, Invalid):
        raise StacError(EIO, f"collection {cid}: {page.reason}")
    return [i for doc in page.items if isinstance(i := doc.get("id"), str) and i]
