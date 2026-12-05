"""The interface of every STAC source (§14)."""

from typing import Protocol

from stacfs.backends.capabilities import Capabilities
from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.page import Page
from stacfs.invalid import Invalid
from stacfs.query.model import Query


class Backend(Protocol):
    """A STAC API or a static catalog; every document it returns is normalized.

    Methods raise ``StacError`` when the source fails.
    """

    def root(self) -> Doc:
        """Return the root document: a landing page, catalog, or collection."""
        ...

    def capabilities(self) -> Capabilities:
        """Return what the source can evaluate on its side."""
        ...

    def collections(self) -> tuple[Doc, ...]:
        """Return every collection, in source order, unique by ID."""
        ...

    def collection(self, cid: str) -> Doc | None:
        """Return the collection ``cid``, or ``None`` when it does not exist."""
        ...

    def item(self, cid: str, iid: str) -> Doc | None:
        """Return the item ``iid`` of collection ``cid``, or ``None``."""
        ...

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        """Return the page at ``cursor``, or the first page without one.

        ``Invalid`` means that the source cannot evaluate ``query``.
        """
        ...

    def queryables(self, cid: str | None) -> Doc | None:
        """Return the queryables of the source, or of collection ``cid``.

        ``None`` means that the source does not offer them (§6.4).
        """
        ...
