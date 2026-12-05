"""The central directory of a remote zip (§8.7, D34)."""

import io
import struct
import zipfile
from collections.abc import Buffer, Callable

from stacfs.config.net import MIB
from stacfs.invalid import Invalid
from stacfs.net.window import Window
from stacfs.zips.coding import Coding
from stacfs.zips.contents import Contents
from stacfs.zips.member import Member

TAIL = MIB
MOST = 64 * MIB


def central(
    read: Callable[[Window], bytes], total: int, *, tail: int = TAIL, most: int = MOST
) -> Contents | Invalid:
    """Return the members of a zip of ``total`` bytes.

    The first request reads the last ``tail`` bytes; a central directory that
    starts before them takes one more request, of at most ``most`` bytes.
    ``zipfile`` parses the bytes from a read-only view; it never sees a URL.

    Args:
        read: Returns the bytes of a window of the zip.
        total: The zip size.
        tail: Bytes of the first request.
        most: The largest second request.

    Returns:
        The members, or why the central directory is not usable.
    """
    try:
        with zipfile.ZipFile(_View(read, total, tail, most)) as found:
            infos, end = found.infolist(), found.start_dir
    except (
        zipfile.BadZipFile,
        NotImplementedError,
        ValueError,
        EOFError,
        struct.error,
    ):
        return Invalid("not a readable zip central directory")
    return Contents(
        tuple(
            Member(
                i,
                z.orig_filename,
                z.flag_bits,
                z.header_offset,
                Coding(z.compress_type, z.compress_size, z.file_size, z.CRC),
            )
            for i, z in enumerate(infos)
        ),
        end,
    )


class _View(io.RawIOBase):
    """A read-only file over the end of a remote zip.

    :ivar _read: Returns the bytes of a window.
    :ivar _total: The zip size.
    :ivar _most: The largest second request.
    :ivar _start: Offset of ``_data`` in the zip.
    :ivar _data: The bytes held so far.
    :ivar _pos: The file position.
    """

    _read: Callable[[Window], bytes]
    _total: int
    _most: int
    _start: int
    _data: bytes
    _pos: int

    def __init__(
        self, read: Callable[[Window], bytes], total: int, tail: int, most: int
    ) -> None:
        """Read the last ``tail`` bytes.

        Args:
            read: Returns the bytes of a window of the zip.
            total: The zip size.
            tail: Bytes of the first request.
            most: The largest second request.

        Raises:
            zipfile.BadZipFile: For an empty zip or a short reply.
        """
        super().__init__()
        if total <= 0:
            raise zipfile.BadZipFile("empty")
        self._read, self._total, self._most = read, total, most
        self._start = max(0, total - tail)
        self._data = read(Window(self._start, total))
        self._pos = 0
        if len(self._data) != total - self._start:
            raise zipfile.BadZipFile("short read")

    def readable(self) -> bool:
        """Return ``True``."""
        return True

    def seekable(self) -> bool:
        """Return ``True``."""
        return True

    def tell(self) -> int:
        """Return the position."""
        return self._pos

    def seek(
        self,
        offset: int,
        whence: int = io.SEEK_SET,  # prr: noqa: PRR026
        /,
    ) -> int:
        """Move the position; it must stay within the zip.

        Args:
            offset: The move.
            whence: What ``offset`` counts from, as in ``io``.

        Returns:
            The new position.

        Raises:
            OSError: For a position outside the zip.
        """
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self._pos, io.SEEK_END: self._total}
        pos = base[whence] + offset
        if not 0 <= pos <= self._total:
            raise OSError("seek outside the zip")
        self._pos = pos
        return pos

    def readinto(self, buffer: Buffer) -> int:
        """Copy bytes from the position; load the bytes before the tail once.

        A second load, or one of more than ``most`` bytes, raises
        ``zipfile.BadZipFile``.

        Args:
            buffer: Receives the bytes.

        Returns:
            The number of bytes copied.
        """
        view = memoryview(buffer).cast("B")
        if self._pos < self._start:
            self._load()
        chunk = self._data[self._pos - self._start :][: len(view)]
        view[: len(chunk)] = chunk
        self._pos += len(chunk)
        return len(chunk)

    def _load(self) -> None:
        if self._start - self._pos > self._most or self._start == 0:
            raise zipfile.BadZipFile("central directory too large")
        found = self._read(Window(self._pos, self._start))
        if len(found) != self._start - self._pos:
            raise zipfile.BadZipFile("short read")
        self._data = found + self._data
        self._most, self._start = 0, self._pos
