"""A zip cache over in-memory zips, with a controllable transport."""

import threading
from dataclasses import dataclass, field
from pathlib import Path

from stacfs.config.zips import Zips
from stacfs.errors import StacError
from stacfs.net.sink import Sink
from stacfs.net.window import Window
from stacfs.zips.arrange import arrange
from stacfs.zips.cache import ZipCache
from stacfs.zips.central import central
from stacfs.zips.contents import Contents
from stacfs.zips.hold import Hold
from stacfs.zips.layout import Layout
from stacfs.zips.member import Member
from stacfs.zips.space import Space
from tests.zips.packed import Ranges


def shape(data: bytes) -> Layout:
    found = central(Ranges(data), len(data))
    assert isinstance(found, Contents)
    return arrange(found)


@dataclass
class Net:
    """Serves zips by URL in chunks; it can pause, cut, or fail streams."""

    zips: dict[str, bytes]
    chunk: int = 512
    fail: bool = False
    cut: int | None = None
    paused: threading.Event | None = None
    pause_at: int = 1
    asked: list[tuple[str, int]] = field(default_factory=list)
    windows: list[Window] = field(default_factory=list)
    blocked: threading.Event = field(default_factory=threading.Event)

    def __call__(self, url: str, sink: Sink, window: Window) -> int:
        self.asked.append((url, window.start))
        self.windows.append(window)
        if self.fail:
            raise StacError(5, "GET https://x/z.zip: ReadError")
        data = self.zips[url][window.start : self.cut or window.stop]
        taken = 0
        for at in range(0, len(data), self.chunk):
            if self.paused is not None and window.start + at >= self.pause_at:
                self.blocked.set()
                self.paused.wait(5)
            piece = data[at : at + self.chunk]
            got = sink(piece)
            taken += got
            if got < len(piece):
                break
        return taken


@dataclass
class Rig:
    """A zip cache, its transport, and a clock."""

    cache: ZipCache
    space: Space
    net: Net
    now: list[float]
    root: Path

    def open(self, url: str, name: str) -> Hold:
        found = shape(self.net.zips[url])
        return self.cache.hold(url, len(self.net.zips[url]), found, member(found, name))

    def read(self, hold: Hold) -> bytes:
        return self.cache.read(hold, 0, hold.member.size + 1)

    def files(self) -> list[str]:
        return sorted(
            str(p.relative_to(self.root)) for p in self.root.rglob("*") if p.is_file()
        )


def member(found: Layout, name: str) -> Member:
    return found.files[tuple(name.split("/"))]


def rig(
    root: Path,
    net: Net,
    *,
    retries: int = 1,
    count: int = Zips.count,
    cache: int = Zips.cache,
    idle: float = Zips.idle,
    jump: int = Zips.jump,
) -> Rig:
    now = [0.0]
    space = Space(root, Zips(count, cache, idle, jump), clock=lambda: now[0])
    return Rig(ZipCache(space, net, jump=jump, retries=retries), space, net, now, root)
