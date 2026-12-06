"""A token that a credential command issued (§9.2)."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Issued:
    """A token and its lifetime.

    :ivar value: The token; never logged or served.
    :ivar life: Seconds it stays valid, when the output states it.
    """

    value: str = field(repr=False)
    life: float | None = None
