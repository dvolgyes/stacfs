"""The ``queryables.json`` files of providers and collections (§3, §6.4)."""

from errno import ENOENT

from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.source import Source
from stacfs.project.redacted import redacted
from stacfs.project.text import text

NAME = "queryables.json"


def queryables(source: Source, cid: str | None, rest: tuple[str, ...]) -> Blob:
    """Return the server's queryables of the source or of collection ``cid``.

    Only a STAC API with the ``filter`` extension offers them; its document
    is shown with hrefs redacted (§8.6).

    Args:
        source: The provider.
        cid: The collection ID; ``None`` for the provider.
        rest: The names below the file.

    Returns:
        The file.

    Raises:
        StacError: ``ENOENT`` when the server does not offer them, or for a
            name below the file.
    """
    offered = not rest and source.backend.capabilities().filter
    doc = source.backend.queryables(cid) if offered else None
    if doc is None:
        raise StacError(ENOENT, "")
    return Blob(text(redacted(doc)))
