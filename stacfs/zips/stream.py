"""The plan of one stream of a zip, under the zip cache lock (D34)."""

import threading
from pathlib import Path
from typing import IO

from stacfs.invalid import Invalid
from stacfs.zips.archive import Archive
from stacfs.zips.member import Member
from stacfs.zips.space import Space

TOO_LARGE = "a requested member does not fit in zip_cache_bytes"


class Stream:
    """Decides what one stream extracts and stores its output.

    A member is written to ``{index}.part`` in the zip directory and
    renamed to ``{index}`` only after its checks pass. Files are created
    and renamed under the lock, so a dropped zip gets no new file.

    :ivar ended: Whether the plan ended the stream.
    :ivar finished: Members complete or failed in this stream.
    :ivar _lock: The zip cache lock.
    :ivar _space: The zip cache bytes.
    :ivar _archive: The zip state.
    :ivar _jump: Most bytes the stream skips.
    :ivar _out: The output of the member being extracted.
    """

    ended: bool
    finished: int
    _lock: threading.Condition
    _space: Space
    _archive: Archive
    _jump: int
    _out: IO[bytes] | None

    def __init__(
        self, lock: threading.Condition, space: Space, archive: Archive, jump: int
    ) -> None:
        """Plan a stream of ``archive``.

        Args:
            lock: The zip cache lock.
            space: The zip cache bytes.
            archive: The zip state.
            jump: Most bytes the stream skips.
        """
        self.ended, self.finished = False, 0
        self._lock, self._space, self._archive, self._jump = lock, space, archive, jump
        self._out = None

    def next(self, pos: int) -> Member | None:
        """Return the next member at or after ``pos``; ``None`` ends the stream.

        Args:
            pos: The zip offset of the stream.

        Returns:
            The member, or ``None``.
        """
        with self._lock:
            found = self._archive.ahead(pos, self._jump)
        self.ended = found is None
        return found

    def keep(self, member: Member, pos: int) -> bool:
        """Return whether the stream goes on with ``member``.

        Args:
            member: The member being extracted.
            pos: The zip offset of the stream.

        Returns:
            Whether the stream goes on.
        """
        with self._lock:
            found = self._archive.keeps(member, pos, self._jump)
        self.ended = not found
        return found

    def begin(self, member: Member) -> IO[bytes] | None:
        """Reserve the bytes of ``member`` and return its output.

        A wanted member can remove members of other zips; when it still
        does not fit, the waiting reads fail. A member that does not fit
        ends the stream. The output is created before the bytes are
        reserved, so an output that cannot be created reserves nothing.

        Args:
            member: The next member.

        Returns:
            The output, or ``None``.
        """
        archive = self._archive
        part = archive.origin.folder / f"{member.index}.part"
        with self._lock:
            wanted = member.index in archive.wanted
            out = None if archive.status.dropped else part.open("wb")
            fits = out is not None and self._space.reserve(
                archive, member, evict=wanted
            )
            if wanted and not fits:
                archive.fail(TOO_LARGE)
                self._lock.notify_all()
            if out is not None and not fits:
                out.close()
                part.unlink()
                out = None
            self._out = out
        self.ended = not fits
        return self._out

    def finish(self, member: Member, failure: Invalid | None) -> None:
        """Keep the output of a complete member, or remove it.

        Args:
            member: The member.
            failure: Why the member failed a check, or ``None``.
        """
        part = self._close(member)
        archive = self._archive
        with self._lock:
            archive.wanted.pop(member.index, None)
            if failure is None and not archive.status.dropped:
                part.rename(archive.origin.folder / str(member.index))
                archive.done.add(member.index)
            else:
                part.unlink(missing_ok=True)
                self._space.used -= member.size
            if failure is not None:
                archive.failed[member.index] = failure.reason
            self.finished += 1
            self._lock.notify_all()

    def abandon(self, member: Member) -> None:
        """Remove the partial output of ``member``.

        Args:
            member: The member.
        """
        self._close(member).unlink(missing_ok=True)
        with self._lock:
            self._space.used -= member.size

    def _close(self, member: Member) -> Path:
        if self._out is not None:
            self._out.close()
            self._out = None
        return self._archive.origin.folder / f"{member.index}.part"
