"""The fixed layout of one kind of object directory (§3, §7)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Level:
    """The entries of an object directory that do not come from its keys.

    :ivar doc: The file with the full object, such as ``item.json``.
    :ivar fixed: The names of the fixed entries, which win over keys (§4.2).
    :ivar nested: The keys that become directories instead of files.
    """

    doc: str
    fixed: frozenset[str]
    nested: frozenset[str]
