"""Stable inode numbers (§11)."""

import hashlib

FLOOR = 1024


def ino(path: str) -> int:
    """Return the first 63 bits of the BLAKE2b hash of ``path``, at least ``FLOOR``."""
    value = int.from_bytes(hashlib.blake2b(path.encode(), digest_size=8).digest()) >> 1
    return value + FLOOR if value < FLOOR else value
