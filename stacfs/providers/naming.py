"""The directory names of a provider's collections (D33)."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Naming:
    """The directory name of each collection, and the way back.

    :ivar names: Collection ID to directory name, in source order.
    :ivar ids: Directory name to collection ID.
    :ivar notes: Collections whose title is not used, for the error log.
    """

    names: dict[str, str] = field(default_factory=dict)
    ids: dict[str, str] = field(default_factory=dict)
    notes: tuple[str, ...] = ()
