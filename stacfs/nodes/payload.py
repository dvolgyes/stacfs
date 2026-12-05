"""An asset data file node (§8)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Payload:
    """A byte-exact proxy of a remote object.

    :ivar url: The URL that is read; never shown.
    :ivar size: The object size in bytes.
    """

    url: str
    size: int
