"""Whether the result pages of a query come slim from a source (§5.4)."""

from stacfs.backends.capabilities import Capabilities
from stacfs.query.model import Query


def slimmed(caps: Capabilities, query: Query) -> bool:
    """Return whether result pages of ``query`` ask the source for fewer fields.

    Args:
        caps: The source's capabilities.
        query: The effective filter; its own ``fields`` is sent as it is.

    Returns:
        Whether the source has item search with ``fields`` and the query
        has no ``fields`` of its own.
    """
    return caps.search and caps.fields and all(k != "fields" for k, _ in query.extra)
