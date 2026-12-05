"""One member of a zip, from its central directory entry (D34)."""

from dataclasses import dataclass

from stacfs.zips.coding import Coding

UTF8 = 0x800


@dataclass(frozen=True)
class Member:
    """The central directory attributes of a member.

    :ivar index: Position in the central directory.
    :ivar name: The member path as the zip names it; untrusted.
    :ivar flags: The general purpose flags; bit 0 marks encryption.
    :ivar offset: Offset of the local header in the zip.
    :ivar data: How the member data is stored.
    """

    index: int
    name: str
    flags: int
    offset: int
    data: Coding

    @property
    def raw(self) -> bytes:
        """The encoded name, as the local header must hold it."""
        return self.name.encode("utf-8" if self.flags & UTF8 else "cp437")

    @property
    def size(self) -> int:
        """Bytes after decompression."""
        return self.data.size
