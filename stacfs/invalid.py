"""A validation outcome: why untrusted input was refused."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Invalid:
    """A refusal of untrusted input.

    :ivar reason: Why the input was refused; safe to show to the user.
    """

    reason: str
