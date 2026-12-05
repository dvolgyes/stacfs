"""The default result set of a collection directory (§4.3, §5.1)."""

from stacfs.nodes.mount import Mount
from stacfs.nodes.source import Source
from stacfs.query.bounds import Bounds
from stacfs.query.model import Query
from stacfs.results.resultset import ResultSet


def listing(mount: Mount, source: Source, cid: str) -> ResultSet:
    """Return the result set of the empty query at collection scope."""
    query = Query(Bounds(collections=frozenset({cid})))
    return mount.results.get(source.spec.name, source.backend, query)
