"""Recent errors, for ``/.stac/log.jsonl`` and ``/{p}/status.jsonl`` (§12, D12)."""

import errno
import json
import re
import time
from collections.abc import Iterable

from loguru import logger

from stacfs.clean import clean
from stacfs.journal import Journal
from stacfs.net.redact import redact
from stacfs.paths.owner import owner
from stacfs.snapshot import Snapshot

KEPT = "kept"
URL = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s\"'<>]+")


class ErrorLog:
    """A bounded, thread-safe log of recent errors, for the mount and each provider.

    Each error is one JSON line, kept once and shared by the mount log and
    the log of its provider. A read takes a snapshot of the lines without a
    copy. URLs in the path and message lose their user info and query
    values, so no credential reaches a log.

    :ivar _lines: The lines of the mount.
    :ivar _providers: The lines of each provider.
    :ivar _none: The empty log of a name that is not a provider.
    :ivar _names: The provider names.
    """

    _lines: Journal
    _providers: dict[str, Journal]
    _none: Journal
    _names: frozenset[str]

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
        self._lines = Journal(size)
        self._providers = {n: Journal(kept) for n in providers}
        self._none = Journal(1)
        self._names = frozenset(self._providers)

    def add(self, path: str, message: str, *, code: int | None = None) -> None:
        """Record an error, and log it: an error with ``code``, else a warning.

        Args:
            path: Mount path or subject of the error.
            message: The reason.
            code: The errno that the operation returned, when it failed.
        """
        name = owner(path, self._names)
        found = {
            "time": _now(None),
            "provider": name,
            "path": _safe(path),
            "errno": None if code is None else errno.errorcode.get(code),
            "message": _safe(message),
        }
        kept = logger.bind(**{KEPT: True})
        if code is None:
            kept.warning("{path}: {message}", **found)
        else:
            kept.error("{path}: {message} ({errno})", **found)
        line = json.dumps(found).encode() + b"\n"
        self._lines.append(line)
        if name is not None:
            self._providers[name].append(line)

    def note(self, message: str, *, at: float | None = None) -> None:
        """Record a warning or error that names no mount path, without logging it.

        Args:
            message: The text; a retry of a request, for example.
            at: When it happened, in seconds since the epoch; now when ``None``.
        """
        found = {
            "time": _now(at),
            "provider": None,
            "path": None,
            "errno": None,
            "message": _safe(message),
        }
        self._lines.append(json.dumps(found).encode() + b"\n")

    def lines(self) -> Snapshot:
        """Return every kept line of the mount, oldest first.

        Each line is an object with ``time`` (UTC), ``provider`` (or
        ``null``), ``path`` (``null`` for a note), ``errno`` (its symbolic name, or ``null``), and
        ``message``.
        """
        return self._lines.snapshot()

    def status(self, name: str) -> Snapshot:
        """Return the kept lines of the provider ``name``, oldest first.

        Args:
            name: A provider name.

        Returns:
            The lines, as :meth:`lines` gives them; empty for an unknown name.
        """
        return self._providers.get(name, self._none).snapshot()


def _now(at: float | None) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))


def _safe(text: str) -> str:
    return clean(URL.sub(lambda m: redact(m.group()), text))
