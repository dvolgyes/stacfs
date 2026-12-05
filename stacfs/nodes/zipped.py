"""A member file of a zip product directory (§8.7, D34)."""

from dataclasses import dataclass, field

from stacfs.zips.member import Member
from stacfs.zips.unzip import Unzip


@dataclass(frozen=True)
class Zipped:
    """A zip member; its bytes come from the zip cache after their checks.

    :ivar url: The zip URL; never shown.
    :ivar total: The zip size.
    :ivar member: The member.
    :ivar label: Names the member and the zip data file in error messages.
    :ivar unzip: Extracts and serves the member.
    """

    url: str
    total: int
    member: Member
    label: str
    unzip: Unzip = field(compare=False)
