"""How long cached documents, result sets, and tokens live (§8, §9.2, §13)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Lifetimes:
    """Lifetimes in seconds.

    :ivar item: An item stays cached (``item_ttl_seconds``).
    :ivar meta: A catalog or collection stays cached (``meta_ttl_seconds``).
    :ivar result: A result set lives without access (``result_ttl_seconds``).
    :ivar margin: Tokens are replaced this long before expiry (``token_refresh_margin_seconds``).
    :ivar failure: A failed size request other than 404 or 410 stays known
        (``failure_ttl_seconds``).
    """

    item: float = 3600.0
    meta: float = 300.0
    result: float = 300.0
    margin: float = 300.0
    failure: float = 60.0
