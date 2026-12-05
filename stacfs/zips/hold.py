"""An open file handle on a zip member (D34)."""

from dataclasses import dataclass

from stacfs.zips.archive import Archive
from stacfs.zips.member import Member


@dataclass(frozen=True, eq=False)
class Hold:
    """A member that an open file handle holds.

    :ivar archive: The zip state.
    :ivar member: The member.
    :ivar label: Names the member in error messages.
    """

    archive: Archive
    member: Member
    label: str = ""
