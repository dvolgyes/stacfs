"""The local header of a member (D34)."""

import struct

from stacfs.invalid import Invalid
from stacfs.zips.decoder import DEFLATED, ENCRYPTED, STORED
from stacfs.zips.member import Member

FIXED = struct.Struct("<4s5H3I2H")
SIGNATURE = b"PK\x03\x04"


def mismatch(header: bytes, member: Member) -> Invalid | None:
    """Return why the local ``header`` cannot start ``member``, else ``None``.

    The header must have the zip signature, and the method and name of the
    central directory entry. The member must be stored or deflated, not
    encrypted, and a stored member must keep its size.

    Args:
        header: The fixed part, the name, and the extra field.
        member: The central directory entry.

    Returns:
        The reason, or ``None``.
    """
    signature, _, _, method, *_, length, _ = FIXED.unpack_from(header)
    name = header[FIXED.size : FIXED.size + length]
    if signature != SIGNATURE or method != member.data.method or name != member.raw:
        return Invalid("the local header does not match the central directory")
    if member.flags & ENCRYPTED or member.data.method not in {STORED, DEFLATED}:
        return Invalid("encrypted or with an unknown compression method")
    if member.data.method == STORED and member.data.packed != member.size:
        return Invalid("stored with a compressed size that differs from its size")
    return None
