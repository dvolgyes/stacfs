"""A request URL and headers after a credential was applied (§9.2)."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Signed:
    """What a credential adds to one request.

    The URL can carry a token and must never be stored, logged, or served.

    :ivar url: The URL to request.
    :ivar headers: Extra request headers.
    """

    url: str
    headers: tuple[tuple[str, str], ...] = ()
