"""A fixed request header as a credential (§9.2)."""

from dataclasses import dataclass, field

from stacfs.auth.signed import Signed


@dataclass(frozen=True)
class Header:
    """A header such as ``X-API-Key`` with a fixed value.

    :ivar name: The header name.
    :ivar value: The secret value; never logged or served.
    """

    name: str
    value: str = field(repr=False)

    def sign(self, url: str) -> Signed:
        """Add the header."""
        return Signed(url, ((self.name, self.value),))

    def renew(self) -> bool:
        """A fixed value cannot be renewed."""
        return False
