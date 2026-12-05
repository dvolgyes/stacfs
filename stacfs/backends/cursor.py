"""The position of the next page of a search (§5.1)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Cursor:
    """Where the next page starts.

    An API cursor is a server ``next`` link; a static cursor is a position in
    the traversal order.

    :ivar url: The URL of the next request; empty for a static cursor.
    :ivar method: ``GET`` or ``POST``.
    :ivar body: The canonical JSON text of a POST body.
    :ivar offset: The traversal position of a static cursor.
    """

    url: str = ""
    method: str = "GET"
    body: str | None = None
    offset: int = 0
