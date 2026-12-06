"""The zip cache of a mount: extraction threads and waiting reads (§8.7, D34)."""

import threading
from collections.abc import Callable
from errno import EIO
from functools import partial

from stacfs.errors import StacError
from stacfs.net.window import Window
from stacfs.zips.archive import Archive
from stacfs.zips.download import Download
from stacfs.zips.hold import Hold
from stacfs.zips.layout import Layout
from stacfs.zips.member import Member
from stacfs.zips.space import Space
from stacfs.zips.stream import Stream
from stacfs.zips.unpacker import Unpacker

SPAN = 16 << 20


class ZipCache:
    """Extracts zip members on demand and serves them after their checks.

    One worker thread per zip runs its streams. A stream asks for
    consecutive windows of at most :data:`SPAN` bytes, so a stream that ends
    early leaves little of a reply unread. A read waits until its member is
    complete, failed, or no longer served.

    :ivar _lock: Guards ``_space`` and every zip state.
    :ivar _space: The zips and their bytes.
    :ivar _download: Streams a window of a zip.
    :ivar _jump: Most bytes a stream skips.
    :ivar _retries: Streams in a row without progress before reads fail.
    :ivar _spawn: Runs a worker.
    """

    _lock: threading.Condition
    _space: Space
    _download: Download
    _jump: int
    _retries: int
    _spawn: Callable[[Callable[[], None]], None]

    def __init__(
        self,
        space: Space,
        download: Download,
        *,
        jump: int,
        retries: int,
        spawn: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        """Create the cache.

        Args:
            space: The zips and their bytes.
            download: Streams a window of a zip.
            jump: Most bytes a stream skips (``zip_jump_bytes``).
            retries: Streams in a row without progress before reads fail.
            spawn: Runs a worker; a daemon thread by default.
        """
        self._lock = threading.Condition()
        self._space, self._download = space, download
        self._jump, self._retries = jump, retries
        self._spawn = spawn or (
            lambda run: threading.Thread(target=run, daemon=True).start()
        )

    def hold(
        self, url: str, total: int, layout: Layout, member: Member, *, label: str = ""
    ) -> Hold:
        """Open a member: pin it and start its extraction when needed.

        Opening can drop other zips; their waiting reads wake up and fail.

        Args:
            url: The zip URL.
            total: The zip size.
            layout: The members of the zip.
            member: A file member of ``layout``.
            label: Names the member in the errors of its reads.

        Returns:
            The handle state.
        """
        with self._lock:
            before = self._space.zips()
            archive = self._space.get(url, total, layout)
            if any(z.status.dropped for z in before):
                self._lock.notify_all()
            archive.pins[member.index] += 1
            archive.want(member)
            for each in self._space.zips():
                self._kick(each)
        return Hold(archive, member, label)

    def read(self, hold: Hold, offset: int, size: int) -> bytes:
        """Return bytes of a member after it is complete and checked.

        Args:
            hold: The handle state.
            offset: The first byte.
            size: Most bytes.

        Returns:
            The bytes.

        Raises:
            StacError: ``EIO`` when the member failed or cannot be served.
        """
        archive, index = hold.archive, hold.member.index
        with self._lock:
            self._space.touch(archive)
            if archive.want(hold.member):
                self._kick(archive)
            generation = archive.status.generation
            while not (
                index in archive.done
                or index in archive.failed
                or archive.status.dropped
                or archive.status.generation != generation
            ):
                self._lock.wait()
            reason = _reason(archive, index, generation)
        if reason:
            raise StacError(EIO, ": ".join(filter(None, (hold.label, reason))))
        with (archive.origin.folder / str(index)).open("rb") as data:
            data.seek(offset)
            return data.read(size)

    def release(self, hold: Hold) -> None:
        """Close a handle; a member of a dropped zip goes with its last handle.

        Args:
            hold: The handle state.
        """
        archive, index = hold.archive, hold.member.index
        with self._lock:
            archive.pins[index] -= 1
            if archive.status.dropped:
                self._space.remove(archive, index)
                for each in self._space.zips():
                    self._kick(each)

    def close(self) -> None:
        """Drop every zip; running streams stop at their next decision."""
        with self._lock:
            self._space.close()
            self._lock.notify_all()

    def _kick(self, archive: Archive) -> None:
        if archive.status.running or archive.status.dropped:
            return
        start = archive.start()
        if start and (start.index in archive.wanted or self._space.fits(start)):
            archive.status.running = True
            self._spawn(partial(self._run, archive))

    def _run(self, archive: Archive) -> None:
        trouble = "the zip extraction stopped"
        try:
            trouble = self._streams(archive)
        except OSError as exc:
            trouble = f"the zip cache could not be written: {exc.strerror}"
        finally:
            if trouble:
                with self._lock:
                    archive.fail(trouble)
                    archive.status.running = False
                    self._lock.notify_all()

    def _streams(self, archive: Archive) -> str:
        misses = 0
        while start := self._first(archive):
            stream = Stream(self._lock, self._space, archive, self._jump)
            sink = Unpacker(stream, start.offset)
            trouble = ""
            try:
                self._windows(
                    archive.origin.url, sink, stream, start.offset, archive.origin.end
                )
            except StacError as exc:
                trouble = exc.message or "the zip stream failed"
            finally:
                sink.close()
            if stream.finished:
                misses = 0
            elif trouble or not stream.ended:
                misses += 1
            if misses > self._retries:
                return trouble or "the zip stream ended early"
        return ""

    def _windows(
        self, url: str, sink: Unpacker, stream: Stream, start: int, end: int
    ) -> None:
        pos = start
        while pos < end and not stream.ended:
            stop = min(pos + SPAN, end)
            if self._download(url, sink.write, Window(pos, stop)) < stop - pos:
                return
            pos = stop

    def _first(self, archive: Archive) -> Member | None:
        with self._lock:
            start = None if archive.status.dropped else archive.start()
            if (
                start
                and start.index not in archive.wanted
                and not self._space.fits(start)
            ):
                start = None
            if start is None:
                archive.status.running = False
            return start


def _reason(archive: Archive, index: int, generation: int) -> str:
    if index in archive.done:
        return ""
    if index in archive.failed:
        return f"the member failed: {archive.failed[index]}"
    if archive.status.generation != generation:
        return archive.status.trouble
    return "the zip left the zip cache"
