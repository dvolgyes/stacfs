"""Fixture zips built in memory."""

import io
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field

from stacfs.net.window import Window

STORED = zipfile.ZIP_STORED
DEFLATED = zipfile.ZIP_DEFLATED


def pack(*members: tuple[str, bytes, int]) -> bytes:
    """Return a zip of ``(name, data, method)`` members, in order."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as zf:
        for name, data, method in members:
            zf.writestr(name, data, compress_type=method)
    return out.getvalue()


@dataclass
class Ranges:
    """Serves windows of ``data`` and records them."""

    data: bytes
    asked: list[Window] = field(default_factory=list)

    def __call__(self, window: Window) -> bytes:
        self.asked.append(window)
        return self.data[window.start : window.stop]


type Read = Callable[[Window], bytes]
