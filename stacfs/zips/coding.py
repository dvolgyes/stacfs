"""How the data of a zip member is stored (D34)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Coding:
    """The data attributes of a member, from its central directory entry.

    :ivar method: The compression method; 0 stored, 8 deflate.
    :ivar packed: Bytes of the member data in the zip.
    :ivar size: Bytes after decompression.
    :ivar crc: The CRC-32 of the decompressed bytes.
    """

    method: int
    packed: int
    size: int
    crc: int
