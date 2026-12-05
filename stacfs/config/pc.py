"""Planetary Computer signing as configured (D21)."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Pc:
    """Planetary Computer SAS signing.

    :ivar key: The optional subscription key, sent only to the token endpoint.
    """

    key: str | None = field(default=None, repr=False)
