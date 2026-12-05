"""Why a request of a result set failed (§5.2)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Failure:
    """A failed request of a result set.

    :ivar code: The errno that reads of the result set return.
    :ivar message: The reason, with redacted URLs only.
    :ivar status: The HTTP status, if the server answered.
    """

    code: int
    message: str
    status: int | None = None
