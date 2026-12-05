"""The item bounds of a result-set walk (§5.1)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Cut:
    """The item bounds of a walk.

    :ivar keep: Items that keep their full document, for the result files.
    :ivar limit: The ``limit`` of the query, over all pages.
    """

    keep: int
    limit: int | None = None
