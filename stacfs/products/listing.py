"""One directory listing of a product tree (§8.7)."""

from dataclasses import dataclass

from stacfs.products.entry import Entry


@dataclass(frozen=True)
class Listing:
    """The usable entries of one OData ``Nodes`` listing.

    :ivar entries: The entries in server order.
    :ivar hidden: How many entries were left out as unusable.
    """

    entries: tuple[Entry, ...]
    hidden: int
