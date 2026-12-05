"""The domain error that the FUSE boundary reports as an errno (§12)."""


class StacError(Exception):
    """A failure with the errno that the FUSE boundary returns.

    An empty message marks an expected miss, which is not logged.

    :ivar code: The errno, such as ``errno.ENOENT``.
    :ivar message: The reason, with redacted URLs only.
    :ivar status: The HTTP status that caused the error, if any.
    """

    code: int
    message: str
    status: int | None

    def __init__(self, code: int, message: str, *, status: int | None = None) -> None:
        """Create the error.

        Args:
            code: The errno for the FUSE boundary.
            message: The reason, with redacted URLs only; empty for an expected miss.
            status: The HTTP status that caused the error, if any.
        """
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status
