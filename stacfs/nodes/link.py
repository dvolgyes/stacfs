"""A symlink node (§4.3)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Link:
    """A symlink to a canonical item directory.

    :ivar target: The relative target.
    """

    target: str
