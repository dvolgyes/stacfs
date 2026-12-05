"""The zips of the zip cache and the disk bytes of their members (D34)."""

import time
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path

from stacfs.config.zips import Zips
from stacfs.zips.archive import Archive
from stacfs.zips.layout import Layout
from stacfs.zips.member import Member
from stacfs.zips.origin import Origin


class Space:
    """The zips with extraction state, least recently used first.

    The caller holds the zip cache lock for every call. Bytes are reserved
    when a member begins and freed when its file is removed.

    :ivar used: Bytes reserved by members that are extracting or complete.
    :ivar _root: The zip cache directory of the mount.
    :ivar _limits: The zip limits.
    :ivar _clock: Monotonic seconds.
    :ivar _zips: Zip URL and size to its state.
    :ivar _count: Zips created so far; names their directories.
    """

    used: int
    _root: Path
    _limits: Zips
    _clock: Callable[[], float]
    _zips: OrderedDict[tuple[str, int], Archive]
    _count: int

    def __init__(
        self, root: Path, limits: Zips, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        """Start empty.

        Args:
            root: The zip cache directory of the mount; created when needed.
            limits: The zip limits.
            clock: Monotonic seconds.
        """
        self.used, self._root, self._limits, self._clock = 0, root, limits, clock
        self._zips, self._count = OrderedDict(), 0

    def get(self, url: str, total: int, layout: Layout) -> Archive:
        """Return the state of a zip and mark it used, creating it when needed.

        Each call drops the zips idle for longer than the idle limit. A new
        zip also drops the state of the same URL with another size, and the
        least recently used zips above the count limit.

        Args:
            url: The zip URL.
            total: The zip size.
            layout: The members of the zip.

        Returns:
            The state.
        """
        now = self._clock()
        for old in [
            z for z in self._zips.values() if now - z.status.last > self._limits.idle
        ]:
            self.drop(old)
        found = self._zips.get((url, total))
        if found is None:
            for old in [z for z in self._zips.values() if z.origin.url == url]:
                self.drop(old)
            while len(self._zips) >= self._limits.count:
                self.drop(next(iter(self._zips.values())))
            self._count += 1
            folder = self._root / str(self._count)
            folder.mkdir(parents=True)
            order = tuple(sorted(layout.files.values(), key=lambda m: m.offset))
            found = Archive(Origin(url, total, order, layout.end, folder))
            self._zips[url, total] = found
        self._zips.move_to_end((url, total))
        found.status.last = now
        return found

    def zips(self) -> list[Archive]:
        """Return the zips, least recently used first."""
        return list(self._zips.values())

    def drop(self, archive: Archive) -> None:
        """Drop a zip: its stream stops and its members without a handle go."""
        archive.status.dropped = True
        self._zips.pop((archive.origin.url, archive.origin.total), None)
        for index in list(archive.done):
            self.remove(archive, index)

    def reserve(self, archive: Archive, member: Member, *, evict: bool) -> bool:
        """Reserve the bytes of ``member``; return whether they fit.

        With ``evict``, complete members without a handle go, those of the
        least recently used zips first, until the member fits.
        """
        limit = self._limits.cache
        others = [z for z in self._zips.values() if z is not archive]
        for other in [*others, archive] if evict else []:
            for index in list(other.done):
                if self.used + member.size <= limit:
                    break
                self.remove(other, index)
        if self.used + member.size > limit:
            return False
        self.used += member.size
        return True

    def touch(self, archive: Archive) -> None:
        """Mark a zip used."""
        archive.status.last = self._clock()
        if not archive.status.dropped:
            self._zips.move_to_end((archive.origin.url, archive.origin.total))

    def fits(self, member: Member) -> bool:
        """Return whether ``member`` fits without removing other members."""
        return self.used + member.size <= self._limits.cache

    def remove(self, archive: Archive, index: int) -> None:
        """Remove a complete member unless a handle holds it."""
        if archive.pins[index] or index not in archive.done:
            return
        archive.done.discard(index)
        (archive.origin.folder / str(index)).unlink(missing_ok=True)
        self.used -= _size(archive, index)

    def close(self) -> None:
        """Drop every zip; the mount removes the directory at unmount."""
        for archive in self.zips():
            self.drop(archive)


def _size(archive: Archive, index: int) -> int:
    return next(m.size for m in archive.origin.order if m.index == index)
