"""A Copernicus Data Space account (D30); its values are never shown."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Account:
    """A username and password, kept in memory only.

    :ivar user: The username.
    :ivar password: The password.
    """

    user: str = field(repr=False)
    password: str = field(repr=False)
