"""A directory node."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Folder:
    """A directory whose entries are listed on demand.

    :ivar names: Lists the entry names, in listing order.
    :ivar writable: Whether query directories can be made in it (§10).
    """

    names: Callable[[], Iterable[str]]
    writable: bool = False
