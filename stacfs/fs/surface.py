"""The writable query surface of the mount (§6.2, §6.3, §10)."""

import os
from collections.abc import Callable
from errno import EBADF, EINVAL, ENOENT, EROFS

from stacfs._vendor.mfusepy import FuseOSError
from stacfs.fs.commit import commit
from stacfs.fs.draft import Draft
from stacfs.fs.guard import Guard
from stacfs.fs.handles import Handles
from stacfs.fs.held import Held
from stacfs.fs.refusals import Refusals
from stacfs.nodes.blob import Blob
from stacfs.nodes.mkdir import mkdir
from stacfs.nodes.mount import Mount
from stacfs.nodes.payload import Payload
from stacfs.nodes.rmdir import rmdir
from stacfs.search.filterdir import filterdir
from stacfs.search.written import Written

type Opened = tuple[Blob | Payload, int] | Draft | Held


class Surface(Refusals):
    """Query directories and written ``filter.json`` files; other mutations are refused.

    A write handle owns a ``Draft``; ``flush``, which runs inside ``close``,
    commits it, and ``release`` commits what no flush saw (§6.3).

    :ivar _mount: The mount state.
    :ivar _handles: Open files: a node and its inode number, a draft, or a
        held zip member.
    :ivar _invalidate: Drops the kernel's attributes and pages of a mount path.
    """

    _mount: Mount
    _handles: Handles[Opened]
    _invalidate: Callable[[str], object]

    def mkdir(self, path: str, mode: int) -> int:
        """Register a written-form query directory.

        Args:
            path: The new directory.
            mode: Unused; the mode is fixed.

        Returns:
            ``0``.
        """
        del mode
        with Guard(self._mount.log, path):
            mkdir(self._mount, path)
            return 0

    def rmdir(self, path: str) -> int:
        """Remove a written-form query directory and those below it.

        Args:
            path: The directory.

        Returns:
            ``0``.
        """
        with Guard(self._mount.log, path):
            rmdir(self._mount, path)
            return 0

    def create(self, path: str, mode: int, flags: int) -> int:
        """Open a new ``filter.json`` for writing.

        Args:
            path: The file.
            mode: Unused; the mode is fixed.
            flags: Unused; the draft starts empty.

        Returns:
            The new handle.
        """
        del mode, flags
        with Guard(self._mount.log, path):
            where, _ = self._filter(path)
            return self._handles.add(Draft(where, bytearray()))

    def truncate(self, path: str | None, length: int) -> int:
        """Cut or extend a ``filter.json``: its committed bytes and its open drafts.

        mfusepy passes no handle, also for ``ftruncate``; the kernel sends
        ``O_TRUNC`` of ``open`` as a separate truncate after the open.

        Args:
            path: The file; ``None`` when the kernel gives only a handle.
            length: The new size.

        Returns:
            ``0``.

        Raises:
            FuseOSError: ``EBADF`` without a path; ``EFBIG`` above the
                largest filter.
        """
        with Guard(self._mount.log, path):
            if path is None:
                raise FuseOSError(EBADF)
            where, found = self._filter(path)
            draft = Draft(where, bytearray(found.data or b""))
            draft.resize(length)
            for opened in self._handles.states():
                if isinstance(opened, Draft) and opened.where == where:
                    opened.resize(length)
            commit(self._mount.queries, where, bytes(draft.data), self._invalidate)
            return 0

    def write(self, path: str | None, data: bytes, offset: int, fh: int) -> int:
        """Write into the draft of an open ``filter.json``.

        Args:
            path: The file, for the error log; ``None`` when unknown.
            data: The bytes.
            offset: Their position.
            fh: The open file.

        Returns:
            The number of bytes written.

        Raises:
            FuseOSError: ``EBADF`` for a handle without a draft; ``EFBIG``
                above the largest filter.
        """
        with Guard(self._mount.log, path):
            opened = self._handles.get(fh)
            if not isinstance(opened, Draft):
                raise FuseOSError(EBADF)
            return opened.write(data, offset)

    def flush(self, path: str | None, fh: int) -> int:
        """Commit a changed draft at ``close``, so that the next reader sees it.

        A draft that is not JSON is committed too: ``status.json`` then
        reports why the query sends nothing.

        Args:
            path: Unused.
            fh: The open file.

        Returns:
            ``0``.

        Raises:
            FuseOSError: ``EINVAL`` for a changed draft that is not JSON.
        """
        del path
        opened = self._handles.get(fh)
        if not isinstance(opened, Draft) or not opened.dirty:
            return 0
        valid = opened.json()
        opened.dirty = False
        commit(self._mount.queries, opened.where, bytes(opened.data), self._invalidate)
        if not valid:
            raise FuseOSError(EINVAL)
        return 0

    def unlink(self, path: str) -> int:
        """Clear the committed ``filter.json``; the directory becomes pending.

        Args:
            path: The file.

        Returns:
            ``0``.

        Raises:
            FuseOSError: ``ENOENT`` when there is nothing to clear.
        """
        with Guard(self._mount.log, path):
            where, found = self._filter(path)
            if found.data is None:
                raise FuseOSError(ENOENT)
            commit(self._mount.queries, where, None, self._invalidate)
            return 0

    def utimens(self, path: str, times: tuple[int, int] | None) -> int:
        """Accept new times of a ``filter.json`` without effect, so that ``touch`` works.

        Args:
            path: The file.
            times: Unused.

        Returns:
            ``0``.
        """
        del times
        with Guard(self._mount.log, path):
            self._filter(path)
            return 0

    def _draft(self, path: str, flags: int) -> int:
        where, found = self._filter(path)
        cut = bool(flags & os.O_TRUNC)
        start = b"" if cut else found.data or b""
        return self._handles.add(Draft(where, bytearray(start), dirty=cut))

    def _filter(self, path: str) -> tuple[tuple[str, ...], Written]:
        where = filterdir(path)
        if where is None:
            raise FuseOSError(EROFS)
        found = self._mount.queries.find(where)
        if found is None:
            raise FuseOSError(ENOENT)
        return where, found
