"""The parsed configuration of a mount (§9.2, §13)."""

from dataclasses import dataclass, field

from stacfs.assets.rule import Rule
from stacfs.config.entry import Entry
from stacfs.config.limits import Limits
from stacfs.config.mapped import Mapped
from stacfs.config.net import Net
from stacfs.vrt.fill import Fill


@dataclass(frozen=True)
class Config:
    """Everything the config file sets; defaults without one.

    :ivar net: Transport settings.
    :ivar limits: Cache, result, and query limits.
    :ivar credentials: The ``credentials`` list.
    :ivar providers: The ``providers`` list.
    :ivar private: Hosts allowed to resolve to private addresses (``allow_private_hosts``).
    :ivar names: The asset rename rules (``asset_names``), in order.
    :ivar bands: The band table (``asset_bands``), in order, before the
        built-in tables.
    """

    net: Net = field(default_factory=Net)
    limits: Limits = field(default_factory=Limits)
    credentials: tuple[Entry, ...] = ()
    providers: tuple[Mapped, ...] = ()
    private: frozenset[str] = frozenset()
    names: tuple[Rule, ...] = ()
    bands: tuple[Fill, ...] = ()
