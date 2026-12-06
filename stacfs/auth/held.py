"""The state of a credential command (§9.2)."""

import math
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Held:
    """The token of a credential command, and when the command last ran.

    :ivar value: The header value; ``None`` when no token is usable.
    :ivar renew: Time from which the command runs again.
    :ivar until: Time from which the token is not sent.
    :ivar ran: Time of the last run.
    :ivar why: Why no token is usable.
    """

    value: str | None = field(default=None, repr=False)
    renew: float = -math.inf
    until: float = -math.inf
    ran: float = -math.inf
    why: str = "no token"
