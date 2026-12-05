"""The members of a zip and where their data ends (D34)."""

from dataclasses import dataclass

from stacfs.zips.member import Member


@dataclass(frozen=True)
class Contents:
    """What the central directory of a zip states.

    :ivar members: Every member, in central directory order.
    :ivar end: Offset of the central directory; member data lies before it.
    """

    members: tuple[Member, ...]
    end: int
