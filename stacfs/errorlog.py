"""Recent errors, for ``/.stac/log.jsonl`` and ``/{p}/status.jsonl`` (§12, D12)."""

import errno
import json
import re
import threading
import time
from collections import deque
from collections.abc import Iterable

from stacfs.clean import clean
from stacfs.net.redact import redact
from stacfs.paths.owner import owner

URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>]+")


class ErrorLog:
    """A bounded, thread-safe log of recent errors, for the mount and each provider.

    Each error is one JSON line, kept once and shared by the mount log and
    the log of its provider. URLs in the path and message lose their user
    info and query values, so no credential reaches a log.

    :ivar _lines: The lines of the mount, oldest first.
    :ivar _providers: The lines of each provider, oldest first.
    :ivar _names: The provider names.
    :ivar _lock: Guards the lines.
    """

    _lines: deque[bytes]
    _providers: dict[str, deque[bytes]]
    _names: frozenset[str]
    _lock: threading.Lock

    def __init__(
        self,
        *,
        size: int = 1_000_000,
        providers: Iterable[str] = (),
        kept: int = 500,
    ) -> None:
        """Create an empty log.

        Args:
            size: Number of lines of the mount kept; the oldest goes first.
            providers: The provider names; a path below one also goes to its log.
            kept: Number of lines of each provider kept.
        """
        self._lines = deque(maxlen=size)
        self._names = frozenset(providers)
        self._providers = {n: deque(maxlen=kept) for n in self._names}
        self._lock = threading.Lock()

    def add(self, path: str, message: str, *, code: int | None = None) -> None:
        """Record an error.

        Args:
            path: Mount path or subject of the error.
            message: The reason.
            code: The errno that the operation returned, when it failed.
        """
        name = owner(path, self._names)
        found = {
            "time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "provider": name,
            "path": _safe(path),
            "errno": None if code is None else errno.errorcode.get(code),
            "message": _safe(message),
        }
        line = json.dumps(found).encode() + b"\n"
        with self._lock:
            self._lines.append(line)
            if name is not None:
                self._providers[name].append(line)

    def lines(self) -> bytes:
        """Return every kept line of the mount, oldest first.

        Each line is an object with ``time`` (UTC), ``provider`` (or
        ``null``), ``path``, ``errno`` (its symbolic name, or ``null``), and
        ``message``.
        """
        with self._lock:
            return b"".join(self._lines)

    def status(self, name: str) -> bytes:
        """Return the kept lines of the provider ``name``, oldest first.

        Args:
            name: A provider name.

        Returns:
            The lines, as :meth:`lines` gives them; empty for an unknown name.
        """
        with self._lock:
            return b"".join(self._providers.get(name, ()))


def _safe(text: str) -> str:
    return clean(URL.sub(lambda m: redact(m.group()), text))
