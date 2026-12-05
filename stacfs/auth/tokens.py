"""The tokens of an OpenID Connect session (D30)."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Tokens:
    """An access token and the refresh token that replaces it.

    :ivar access: The bearer token.
    :ivar until: POSIX time when ``access`` expires.
    :ivar refresh: The refresh token.
    :ivar renew_until: POSIX time when ``refresh`` expires.
    """

    access: str = field(repr=False)
    until: float
    refresh: str = field(repr=False)
    renew_until: float
