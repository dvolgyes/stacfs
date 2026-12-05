"""What a stream extracts, decided by the zip engine (D34)."""

from typing import IO, Protocol

from stacfs.invalid import Invalid
from stacfs.zips.member import Member


class Plan(Protocol):
    """Decisions and outputs of one stream of zip bytes."""

    def next(self, pos: int) -> Member | None:
        """Return the next member to extract at or after ``pos``; ``None`` ends the stream."""
        ...

    def keep(self, member: Member, pos: int) -> bool:
        """Return whether the stream goes on with ``member`` at ``pos``."""
        ...

    def begin(self, member: Member) -> IO[bytes] | None:
        """Return the output of ``member``; ``None`` ends the stream before it."""
        ...

    def finish(self, member: Member, failure: Invalid | None) -> None:
        """Take the output of ``member``: complete, or failed for ``failure``."""
        ...

    def abandon(self, member: Member) -> None:
        """Discard the partial output of ``member``; it stays not complete."""
        ...
