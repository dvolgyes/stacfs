"""Limits of on-demand zip products (§12.3)."""

from dataclasses import dataclass

from stacfs.config.net import MIB


@dataclass(frozen=True)
class Zips:
    """Zip product limits.

    :ivar count: Most zips with cached members (``max_zip_products``).
    :ivar cache: Bytes of extracted members (``zip_cache_bytes``).
    :ivar idle: Seconds before an unused zip is dropped (``zip_idle_seconds``).
    :ivar jump: Bytes a running stream skips before a new one starts (``zip_jump_bytes``).
    """

    count: int = 3
    cache: int = 8192 * MIB
    idle: float = 1800.0
    jump: int = 64 * MIB
