"""A byte range of a remote object (§8.2)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Window:
    """The bytes ``[start, stop)``; never empty.

    :ivar start: First byte offset.
    :ivar stop: Offset after the last byte.
    """

    start: int
    stop: int

    def __post_init__(self) -> None:
        """Check that the window holds at least one byte.

        Raises:
            ValueError: When ``start`` is negative or ``stop`` is not above it.
        """
        if not 0 <= self.start < self.stop:
            raise ValueError(f"empty or negative byte window {self.start}-{self.stop}")

    def header(self) -> str:
        """Return the closed ``Range`` header value, ``bytes=a-b``."""
        return f"bytes={self.start}-{self.stop - 1}"
