"""The data of one member, decompressed and checked (D34)."""

import zlib

from stacfs.invalid import Invalid
from stacfs.zips.member import Member

STORED = 0
DEFLATED = 8
ENCRYPTED = 0x1


class Decoder:
    """Decodes the data of ``member`` chunk by chunk, never beyond its size.

    :ivar _member: The member.
    :ivar _inflate: The raw deflate state; ``None`` for a stored member.
    :ivar _made: Bytes of output so far.
    :ivar _crc: CRC-32 of the output so far.
    """

    _member: Member
    _inflate: "zlib._Decompress | None"
    _made: int
    _crc: int

    def __init__(self, member: Member) -> None:
        """Start decoding.

        Args:
            member: The member; its method must be stored or deflate.
        """
        self._member = member
        self._inflate = (
            zlib.decompressobj(-15) if member.data.method == DEFLATED else None
        )
        self._made = 0
        self._crc = 0

    def feed(self, chunk: bytes) -> bytes | Invalid:
        """Return the output of ``chunk``, or why the member fails.

        Output above the size in the central directory fails at once, so a
        member never expands beyond its declared size.
        """
        room = self._member.data.size - self._made
        try:
            out = (
                chunk
                if self._inflate is None
                else self._inflate.decompress(chunk, room + 1)
            )
            pending = self._inflate is not None and bool(self._inflate.unconsumed_tail)
        except zlib.error:
            return Invalid("the deflate data is corrupt")
        if len(out) > room or pending:
            return Invalid("the data is larger than the central directory states")
        self._made += len(out)
        self._crc = zlib.crc32(out, self._crc)
        return out

    def check(self) -> Invalid | None:
        """Return why the complete output is wrong, or ``None`` when it matches."""
        if self._made != self._member.data.size:
            return Invalid("the size differs from the central directory")
        if self._crc != self._member.data.crc:
            return Invalid("the CRC-32 differs from the central directory")
        return None
