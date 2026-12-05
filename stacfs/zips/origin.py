"""Where a zip is and where its members go (D34)."""

from dataclasses import dataclass
from pathlib import Path

from stacfs.zips.member import Member


@dataclass(frozen=True)
class Origin:
    """The fixed facts of one zip in the zip cache.

    :ivar url: The zip URL.
    :ivar total: The zip size.
    :ivar order: The listed file members, by local header offset.
    :ivar end: Offset of the central directory; member data lies before it.
    :ivar folder: The directory of the extracted members.
    """

    url: str
    total: int
    order: tuple[Member, ...]
    end: int
    folder: Path
