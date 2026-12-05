"""All limits of a mount, by group (§13)."""

from dataclasses import dataclass, field

from stacfs.config.cache import Cache
from stacfs.config.lifetimes import Lifetimes
from stacfs.config.search import Search
from stacfs.config.zips import Zips


@dataclass(frozen=True)
class Limits:
    """The limit groups.

    :ivar lifetimes: Cache and token lifetimes.
    :ivar search: Search and listing counts.
    :ivar cache: Block cache and spool sizes.
    :ivar zips: Zip product limits.
    """

    lifetimes: Lifetimes = field(default_factory=Lifetimes)
    search: Search = field(default_factory=Search)
    cache: Cache = field(default_factory=Cache)
    zips: Zips = field(default_factory=Zips)
