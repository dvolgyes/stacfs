"""A registered written-form query directory (§6.3)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Written:
    """The state of one written-form query directory.

    :ivar data: The bytes last committed to its ``filter.json``; ``None``
        before the first commit and after ``unlink``.
    :ivar stamp: When the directory was registered or ``data`` committed, in
        nanoseconds since the epoch.
    """

    data: bytes | None = None
    stamp: int = 0
