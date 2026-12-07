"""Recent errors, for ``/.stac/errors.log`` and ``/{p}/status.jsonl`` (§12, D12)."""

import errno
import json
import threading
import time
from collections import deque
from collections.abc import Iterable

from stacfs.clean import clean
from stacfs.paths.owner import owner


class ErrorLog:
    """A bounded, thread-safe log of recent errors, for the mount and each provider.

    :ivar _lines: Entries ``(unix time, path, message)``, oldest first.
    :ivar _providers: Entries ``(unix time, path, message, errno)`` of each
        provider, oldest first.
    :ivar _names: The provider names.
    :ivar _lock: Guards the entries.
    """

    _lines: deque[tuple[float, str, str]]
    _providers: dict[str, deque[tuple[float, str, str, int | None]]]
    _names: frozenset[str]
    _lock: threading.Lock

    def __init__(
        self, *, size: int = 100, providers: Iterable[str] = (), kept: int = 500
    ) -> None:
        """Create an empty log.

        Args:
            size: Number of entries of the mount kept; the oldest goes first.
            providers: The provider names; a path below one also goes to its log.
            kept: Number of entries of each provider kept.
        """
        self._lines = deque(maxlen=size)
        self._names = frozenset(providers)
        self._providers = {n: deque(maxlen=kept) for n in self._names}
        self._lock = threading.Lock()

    def add(self, path: str, message: str, *, code: int | None = None) -> None:
        """Record an error.

        Args:
            path: Mount path or subject of the error.
            message: The reason; must not contain secrets or signed URLs.
            code: The errno that the operation returned, when it failed.
        """
        line = (time.time(), clean(path), clean(message))
        name = owner(path, self._names)
        with self._lock:
            self._lines.append(line)
            if name is not None:
                self._providers[name].append((*line, code))

    def text(self) -> str:
        """Return the log as ``time<TAB>path<TAB>message`` lines, oldest first."""
        with self._lock:
            lines = list(self._lines)
        return "".join(f"{_stamp(at)}\t{path}\t{text}\n" for at, path, text in lines)

    def status(self, name: str) -> bytes:
        """Return the entries of the provider ``name`` as JSON lines, oldest first.

        Args:
            name: A provider name.

        Returns:
            One object per line, with ``time``, ``path``, ``errno`` (its
            symbolic name, or ``null``), and ``message``; empty for an
            unknown name.
        """
        with self._lock:
            lines = list(self._providers.get(name, ()))
        return "".join(
            json.dumps(
                {
                    "time": _stamp(at),
                    "path": path,
                    "errno": None if code is None else errno.errorcode.get(code),
                    "message": text,
                }
            )
            + "\n"
            for at, path, text, code in lines
        ).encode()


def _stamp(at: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))
