"""An asset data file node (§8)."""

from dataclasses import dataclass

from stacfs.net.reach import Reach


@dataclass(frozen=True)
class Payload:
    """A byte-exact proxy of a remote object.

    :ivar url: The URL that is read; never shown.
    :ivar size: The object size in bytes.
    :ivar reach: The category of the provider whose catalog links to it; its
        reads use the client of that category (§9.3).
    """

    url: str
    size: int
    reach: Reach = Reach.PUBLIC
