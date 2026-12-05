"""Sizes of the block cache and the spool (§12, §13)."""

from dataclasses import dataclass

from stacfs.config.net import MIB


@dataclass(frozen=True)
class Cache:
    """Byte limits.

    :ivar blocks: Bytes of the block cache (``block_cache_bytes``).
    :ivar largest: Largest object that is spooled (``max_spool_bytes``).
    :ivar spool: Bytes of the spool (``spool_bytes``).
    """

    blocks: int = 128 * MIB
    largest: int = 2048 * MIB
    spool: int = 8192 * MIB
