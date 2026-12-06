"""The callbacks of the mount (§10, §11, §12)."""

import os
from collections.abc import Callable
from errno import EACCES, EBADF, EINVAL, EIO, EISDIR, ENOTDIR
from pathlib import PurePosixPath
from stat import S_IFDIR, S_IFREG
from typing import ClassVar

from stacfs._vendor.mfusepy import FuseOSError
from stacfs.data.blocks import BLOCK
from stacfs.fs.commit import commit
from stacfs.fs.draft import Draft
from stacfs.fs.guard import Guard
from stacfs.fs.handles import Handles
from stacfs.fs.held import Held
from stacfs.fs.ino import ino
from stacfs.fs.lookup import lookup
from stacfs.fs.stat import stat
from stacfs.fs.surface import Opened, Surface
from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Folder
from stacfs.nodes.link import Link
from stacfs.nodes.mount import Mount
from stacfs.nodes.payload import Payload
from stacfs.nodes.zipped import Zipped

type Entry = tuple[str, dict[str, int], int]


class Stacfs(Surface):
    """The FUSE operations of one mount.

    Every callback resolves its path through the node layer, except the
    callbacks by handle: after ``open``, ``read`` uses the opened node, and
    ``write`` the draft of a written ``filter.json``.

    :ivar use_ns: Times are integer nanoseconds (mfusepy).
    :ivar flag_nullpath_ok: Callbacks by handle accept no path (mfusepy).
    :ivar use_readdir_plus: Listings send the attributes of known entries
        (the vendored mfusepy, D37).
    :ivar _mount: The mount state.
    :ivar _handles: Open files: the node and its inode number.
    :ivar _owner: The user and group IDs that own every entry.
    :ivar _mtime: The modification time of the entries, in nanoseconds.
    :ivar _close: Releases clients and caches at ``destroy``.
    :ivar _invalidate: Drops the kernel's attributes and pages of a mount path.
    """

    use_ns: ClassVar[bool] = True
    flag_nullpath_ok: ClassVar[bool] = True
    use_readdir_plus: ClassVar[bool] = True

    _mount: Mount
    _handles: Handles[Opened]
    _owner: tuple[int, int]
    _mtime: int
    _close: Callable[[], None]
    _invalidate: Callable[[str], object]

    def __init__(
        self,
        mount: Mount,
        *,
        owner: tuple[int, int],
        mtime: int,
        close: Callable[[], None],
        invalidate: Callable[[str], object],
    ) -> None:
        """Create the operations.

        Args:
            mount: The mount state.
            owner: The user and group IDs that own every entry.
            mtime: The modification time of every entry, in nanoseconds;
                below a written query directory, its later stamp wins.
            close: Releases clients and caches at ``destroy``.
            invalidate: Drops the kernel's attributes and pages of a mount
                path; called inside a callback, after a commit (§11).
        """
        self._mount = mount
        self._handles = Handles()
        self._owner = owner
        self._mtime = mtime
        self._close = close
        self._invalidate = invalidate

    def getattr(self, path: str | None, fh: int | None) -> dict[str, int]:
        """Return the attributes of a path or an open file.

        Args:
            path: The path; ``None`` when only the handle is known.
            fh: The open file, if any; it wins over the path.

        Returns:
            The ``stat`` fields.

        Raises:
            FuseOSError: ``EBADF`` for a closed handle without a path; the
                errno of the lookup.
        """
        with Guard(self._mount.log, path):
            held = None if fh is None else self._handles.get(fh)
            opened = held.node() if isinstance(held, Draft | Held) else held
            if opened is None:
                if path is None:
                    raise FuseOSError(EBADF)
                opened = lookup(self._mount, path)
            raw = (
                held.where
                if isinstance(held, Draft)
                else PurePosixPath(path or "/").parts[1:]
            )
            mtime = max(self._mtime, self._mount.queries.stamp(raw))
            return stat(*opened, self._owner, mtime)

    def readdir(self, path: str, fh: int) -> list[Entry]:
        """Return all entries of a directory, with the attributes of the known ones.

        Every offset is ``0``: libfuse buffers the entries of one ``opendir``.
        A known entry carries the attributes that ``getattr`` returns for it,
        and libfuse answers ``READDIRPLUS`` with them; any other carries its
        inode number and type only, and the kernel looks it up (§11). Such
        an entry is a written query directory or a file.

        Args:
            path: The directory.
            fh: Unused; directories have no handles.

        Returns:
            Name, attributes, and offset of each entry.

        Raises:
            FuseOSError: ``ENOTDIR`` for a file; the errno of the lookup.
        """
        del fh
        with Guard(self._mount.log, path):
            node, number = lookup(self._mount, path)
            if not isinstance(node, Folder):
                raise FuseOSError(ENOTDIR)
            raw = PurePosixPath(path).parts[1:]
            queries = self._mount.queries
            mtime = max(self._mtime, queries.stamp(raw))
            known = dict(node.known())
            written = set(queries.children(raw)) if node.writable else set()
            for name in written:
                known.pop(name, None)
            base = path.rstrip("/")
            entries: list[Entry] = [
                (".", {"st_mode": S_IFDIR, "st_ino": number}, 0),
                ("..", {"st_mode": S_IFDIR}, 0),
            ]
            for name in node.names():
                child = ino(f"{base}/{name}")
                found = known.get(name)
                entries.append(
                    (
                        name,
                        {
                            "st_ino": child,
                            "st_mode": S_IFDIR if name in written else S_IFREG,
                        }
                        if found is None
                        else stat(found, child, self._owner, mtime),
                        0,
                    )
                )
            return entries

    def access(self, path: str, amode: int) -> int:
        """Check access: write only to the query surface, execute only to directories.

        Args:
            path: The path.
            amode: The ``os.access`` mode bits.

        Returns:
            ``0`` when allowed.

        Raises:
            FuseOSError: ``EACCES`` when refused; the errno of the lookup.
        """
        with Guard(self._mount.log, path):
            node, _ = lookup(self._mount, path)
            folder = isinstance(node, Folder)
            writable = isinstance(node, Folder | Blob) and node.writable
            if amode & os.W_OK and not writable:
                raise FuseOSError(EACCES)
            if amode & os.X_OK and not folder:
                raise FuseOSError(EACCES)
            return 0

    def open(self, path: str, flags: int) -> int:
        """Open a file; only a written ``filter.json`` opens for writing.

        Args:
            path: The file.
            flags: The ``open`` flags.

        Returns:
            The new handle.

        Raises:
            FuseOSError: ``EROFS`` for writing elsewhere, ``EISDIR`` for a
                directory, ``EINVAL`` for a symlink, ``EIO`` when the check
                of a VRT refuses its data files; the errno of the lookup.
        """
        with Guard(self._mount.log, path):
            if flags & os.O_ACCMODE != os.O_RDONLY:
                return self._draft(path, flags)
            node, number = lookup(self._mount, path)
            if isinstance(node, Folder):
                raise FuseOSError(EISDIR)
            if isinstance(node, Link):
                raise FuseOSError(EINVAL)
            if isinstance(node, Blob) and node.check is not None:
                reason = node.check()
                if reason is not None:
                    self._mount.log.add(path, reason)
                    raise FuseOSError(EIO)
            if isinstance(node, Zipped):
                hold = node.unzip.hold(
                    node.url, node.total, node.member, label=node.label
                )
                return self._handles.add(Held(node, number, hold))
            handle = self._handles.add((node, number))
            if isinstance(node, Payload):
                self._mount.reader.opened(handle, node.url)
            return handle

    def read(self, path: str | None, size: int, offset: int, fh: int) -> bytes:
        """Return bytes of an open file.

        Args:
            path: The file, for the error log; ``None`` when unknown.
            size: The most bytes to return.
            offset: The position of the first byte.
            fh: The open file.

        Returns:
            The bytes; fewer at the end of the file.

        Raises:
            FuseOSError: ``EBADF`` for a closed handle; the errno of the data read.
        """
        with Guard(self._mount.log, path):
            opened = self._handles.get(fh)
            if opened is None:
                raise FuseOSError(EBADF)
            match opened if isinstance(opened, Draft | Held) else opened[0]:
                case Draft(data=draft):
                    return bytes(draft[offset : offset + size])
                case Held(zipped=zipped, hold=hold):
                    return zipped.unzip.read(hold, offset, size)
                case Blob(data=data):
                    return data[offset : offset + size]
                case Payload(url=url, size=total):
                    return self._mount.reader.read(url, offset, size, total, handle=fh)

    def release(self, path: str | None, fh: int) -> int:
        """Close an open file; a changed draft becomes the committed filter.

        A zip member is unpinned in the zip cache.

        Args:
            path: Unused.
            fh: The open file.

        Returns:
            ``0``.
        """
        del path
        opened = self._handles.drop(fh)
        self._mount.reader.release(fh)
        if isinstance(opened, Held):
            opened.zipped.unzip.release(opened.hold)
        if isinstance(opened, Draft) and opened.dirty:
            commit(
                self._mount.queries, opened.where, bytes(opened.data), self._invalidate
            )
        return 0

    def readlink(self, path: str) -> str:
        """Return the target of a symlink.

        Args:
            path: The symlink.

        Returns:
            The relative target.

        Raises:
            FuseOSError: ``EINVAL`` for an entry that is no symlink; the errno
                of the lookup.
        """
        with Guard(self._mount.log, path):
            node, _ = lookup(self._mount, path)
            if not isinstance(node, Link):
                raise FuseOSError(EINVAL)
            return node.target

    def statfs(self, path: str) -> dict[str, int]:
        """Describe a synthetic read-mostly device; reads are best in blocks.

        Args:
            path: Unused.

        Returns:
            The ``statvfs`` fields.
        """
        del path
        return {"f_bsize": BLOCK, "f_frsize": 4096, "f_namemax": 255}

    def destroy(self, path: str) -> None:
        """Release clients and caches when the mount ends.

        Args:
            path: Unused.
        """
        del path
        self._close()
