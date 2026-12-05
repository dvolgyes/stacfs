"""The collections and item links of a static catalog (§3.1, §14)."""

from dataclasses import dataclass, field

from stacfs.backends.doc import Doc


@dataclass(frozen=True)
class Tree:
    """What a breadth-first walk over child links found.

    :ivar collections: Collection ID to its document, in breadth-first order.
    :ivar urls: Collection ID to the URL of its document; ``None`` for a local root.
    :ivar items: Collection ID to its item URLs: its own item links, then the
        item links of its descendant catalogs.
    :ivar notes: Problems for the error log.
    """

    collections: dict[str, Doc] = field(default_factory=dict)
    urls: dict[str, str | None] = field(default_factory=dict)
    items: dict[str, list[str]] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
