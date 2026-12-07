"""A fixed byte range of a growing file, read on demand (§12)."""

from collections.abc import Callable
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Snapshot:
    """The bytes ``start`` to ``stop`` of a growing file, without a copy.

    Taking one costs no copy; each slice reads only its bytes.

    :ivar read: Returns the bytes between two absolute offsets.
    :ivar start: The absolute offset of the first byte.
    :ivar stop: The absolute offset after the last byte.
    """

    read: Callable[[int, int], bytes] = field(compare=False)
    start: int
    stop: int

    def __len__(self) -> int:
        """Return the number of bytes."""
        return self.stop - self.start

    def __getitem__(self, key: slice) -> bytes:
        """Return the bytes of a slice with step 1.

        Args:
            key: The slice, relative to :attr:`start`.

        Returns:
            The bytes; empty for a range that the file no longer keeps.

        Raises:
            ValueError: For a step other than 1.
        """
        first, last, step = key.indices(len(self))
        if step != 1:
            raise ValueError(f"a snapshot slice needs step 1, not {step}")
        if first >= last:
            return b""
        return self.read(self.start + first, self.start + last)

    def __bytes__(self) -> bytes:
        """Return all bytes."""
        return self[:]
