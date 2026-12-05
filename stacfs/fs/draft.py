"""The write buffer of an open ``filter.json`` (§6.3)."""

from dataclasses import dataclass
from errno import EFBIG

from stacfs.errors import StacError
from stacfs.fs.ino import ino
from stacfs.nodes.blob import Blob
from stacfs.strict import loads

LARGEST = 1 << 20


@dataclass
class Draft:
    """The bytes written through one handle, committed at ``release``.

    :ivar where: The segments of the written-form query directory.
    :ivar data: The bytes so far.
    :ivar dirty: Whether the handle changed the bytes; only then is there
        something to commit.
    """

    where: tuple[str, ...]
    data: bytearray
    dirty: bool = False

    def write(self, data: bytes, offset: int) -> int:
        """Write ``data`` at ``offset``; a gap before it becomes zero bytes.

        Args:
            data: The bytes.
            offset: Their position.

        Returns:
            The number of bytes written.
        """
        self.resize(max(len(self.data), offset + len(data)))
        self.data[offset : offset + len(data)] = data
        return len(data)

    def resize(self, length: int) -> None:
        """Cut or extend the bytes to ``length``, with zero bytes.

        Args:
            length: The new size.

        Raises:
            StacError: ``EFBIG`` above ``LARGEST`` bytes.
        """
        if length > LARGEST:
            raise StacError(EFBIG, f"filter.json is larger than {LARGEST} bytes")
        del self.data[length:]
        self.data.extend(bytes(length - len(self.data)))
        self.dirty = True

    def json(self) -> bool:
        """Return whether the bytes are JSON; an unchanged draft passes."""
        if not self.dirty:
            return True
        try:
            loads(bytes(self.data))
        except ValueError:
            return False
        return True

    def node(self) -> tuple[Blob, int]:
        """Return the file as it is now, with its inode number."""
        path = "/".join(("", *self.where, "filter.json"))
        return Blob(bytes(self.data), writable=True), ino(path)
