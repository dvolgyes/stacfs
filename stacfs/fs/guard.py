"""The error boundary of every callback (§12, D15)."""

from errno import EIO
from types import TracebackType

from loguru import logger

from stacfs._vendor.mfusepy import FuseOSError
from stacfs.errorlog import ErrorLog
from stacfs.errors import StacError


class Guard:
    """Turns domain errors into ``FuseOSError`` and logs failures.

    A ``StacError`` gives its errno; its message, when not empty, goes to the
    error log. Any other ``Exception`` gives ``EIO`` and is logged with its
    traceback. ``FuseOSError`` passes unchanged; ``BaseException`` is not caught.

    :ivar _log: The error log of the mount.
    :ivar _path: The path of the callback.
    """

    _log: ErrorLog
    _path: str

    def __init__(self, log: ErrorLog, path: str | None) -> None:
        """Guard one callback.

        Args:
            log: The error log of the mount.
            path: The path of the callback; ``None`` for a callback by handle.
        """
        self._log = log
        self._path = path or "(open handle)"

    def __enter__(self) -> None:
        """Enter the callback."""

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        """Convert the error that ends the callback.

        Args:
            kind: The class of the error, if any.
            error: The error, if any.
            trace: Its traceback, if any.

        Raises:
            FuseOSError: The errno of the error.
        """
        if error is None or isinstance(error, FuseOSError):
            return
        if isinstance(error, StacError):
            if error.message:
                self._log.add(self._path, error.message, code=error.code)
            raise FuseOSError(error.code) from None
        if isinstance(error, Exception):
            logger.opt(exception=(kind, error, trace)).error(
                "callback failed: {}", self._path
            )
            self._log.add(
                self._path, f"internal error: {type(error).__name__}", code=EIO
            )
            raise FuseOSError(EIO) from None
