"""The asset data files of one item directory (§8.1, D36)."""

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Table:
    """The shown assets of an item and their file names.

    :ivar keys: The asset keys shown under ``assets/``, in catalog order.
    :ivar files: Data file name in the item directory to asset key; names
        that two assets share are left out.
    :ivar clashes: One error-log note per shared name.
    :ivar folders: Directory name to asset key, for packed products shown
        in place of a data file (§8.7).
    """

    keys: tuple[str, ...]
    files: Mapping[str, str]
    clashes: tuple[str, ...]
    folders: Mapping[str, str] = field(default_factory=dict)
