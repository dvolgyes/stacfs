"""The directory tree of a zip's members (§8.7, D34)."""

from collections.abc import Mapping
from dataclasses import dataclass

from stacfs.zips.member import Member


@dataclass(frozen=True)
class Layout:
    """Directories and files of a zip.

    :ivar dirs: Directory path to its entry names, in zip order.
    :ivar files: File path to its member.
    :ivar hidden: Members that are not listed.
    :ivar end: Offset of the central directory; member data lies before it.
    """

    dirs: Mapping[tuple[str, ...], tuple[str, ...]]
    files: Mapping[tuple[str, ...], Member]
    hidden: int
    end: int
