"""Bearer tokens from an operator command (§9.2)."""

import math
import subprocess
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from errno import EACCES

from loguru import logger

from stacfs.auth.command import Command
from stacfs.auth.held import Held
from stacfs.auth.printed import printed
from stacfs.auth.renewal import Renewal, Run
from stacfs.auth.signed import Signed
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.net.redact import redact

COOLDOWN = 30.0


class Helper:
    """Tokens that a configured command prints, for one URL prefix.

    The command runs without a shell, with the environment of the mount,
    without the mount's other open files, and with a timeout. It runs when
    no token is held, ``margin`` seconds (at most half the lifetime) before
    the token expires (in the background when a runner is given, see
    :class:`Renewal`), and at the next request after a server refuses the
    token; at most once per ``COOLDOWN`` seconds. A failed run keeps an
    unexpired token. Messages name the prefix, never the arguments or the
    output.

    :ivar _command: The command and the header it fills.
    :ivar _name: Names the credential in messages.
    :ivar _renewal: When the command runs again, and the background runs.
    :ivar _lock: Guards ``_held``.
    :ivar _held: The token and the time of the last run.
    """

    _command: Command
    _name: str
    _renewal: Renewal
    _lock: threading.Lock
    _held: Held

    def __init__(
        self,
        command: Command,
        match: str,
        *,
        margin: float = 300.0,
        clock: Callable[[], float] = time.monotonic,
        run: Run | None = None,
    ) -> None:
        """Create the credential; the command does not run yet.

        Args:
            command: The command and the header it fills.
            match: The URL prefix of the credential.
            margin: Seconds before expiry when the command runs again.
            clock: Monotonic seconds.
            run: Starts a job in the background; ``None`` runs in the request.
        """
        self._command = command
        self._name = f"auth command for {redact(match)}"
        self._renewal = Renewal(margin, clock, run)
        self._lock = threading.Lock()
        self._held = Held()

    def sign(self, url: str) -> Signed:
        """Add the token header, after a run of the command when one is due.

        Args:
            url: The request URL.

        Returns:
            The request with the token header.

        Raises:
            StacError: ``EACCES`` when no token is usable.
        """
        with self._lock:
            now = self._renewal.now()
            held = self._held
            due = (
                "late"
                if held.value is None
                else self._renewal.due(now, held.renew, held.until)
            )
            if due != "fresh" and now - held.ran >= COOLDOWN:
                if due == "late":
                    held = self._held = self._run(held, now)
                else:
                    self._renewal.start(None, self._refresh)
            if held.value is None or now >= held.until:
                raise StacError(EACCES, f"{self._name}: {held.why}")
        return Signed(url, ((self._command.header, held.value),))

    def renew(self) -> bool:
        """Drop a refused token, unless the command ran in the last ``COOLDOWN`` seconds.

        A token that a run within the cooldown gave is kept for the retry,
        because the refused request can have carried an older one.

        Returns:
            ``True``: the retry signs again.
        """
        with self._lock:
            if self._renewal.now() - self._held.ran >= COOLDOWN:
                self._held = replace(
                    self._held, value=None, renew=-math.inf, why="the token was refused"
                )
        return True

    def _refresh(self) -> None:
        now = self._renewal.now()
        with self._lock:
            if now - self._held.ran < COOLDOWN:
                return
            held = self._held = replace(self._held, ran=now)
        fresh = self._run(held, now)
        with self._lock:
            if self._held.ran == now:
                self._held = fresh

    def _run(self, held: Held, now: float) -> Held:
        out = self._output()
        found = printed(out) if isinstance(out, bytes) else out
        if isinstance(found, Invalid):
            logger.warning("{}: {}", self._name, found.reason)
            return replace(held, ran=now, why=found.reason)
        life = found.life or self._command.ttl or math.inf
        logger.info(
            "{}: new token, valid {}",
            self._name,
            "until refused" if math.isinf(life) else f"for {life:g} s",
        )
        scheme = self._command.scheme
        value = f"{scheme} {found.value}" if scheme else found.value
        early = min(self._renewal.margin, life / 2)
        return Held(value, now + life - early, now + life, now, "")

    def _output(self) -> bytes | Invalid:
        timeout = self._command.timeout
        try:
            done = subprocess.run(  # noqa: S603
                self._command.argv,
                stdout=subprocess.PIPE,
                timeout=timeout,
                check=False,
                close_fds=True,
            )
        except subprocess.TimeoutExpired:
            return Invalid(f"timed out after {timeout:g} s")
        except OSError as exc:
            return Invalid(f"cannot run the command: {exc.strerror}")
        if done.returncode:
            return Invalid(f"exited with status {done.returncode}")
        return done.stdout
