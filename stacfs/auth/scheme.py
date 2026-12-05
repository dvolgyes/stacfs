"""The interface of a credential that signs HTTP requests (§9.2)."""

from typing import Protocol

from stacfs.auth.signed import Signed


class Auth(Protocol):
    """A credential for HTTP requests to its URL prefix."""

    def sign(self, url: str) -> Signed:
        """Return the request for ``url`` with this credential applied."""
        ...

    def renew(self) -> bool:
        """Replace a refused token; return whether one retry can help."""
        ...
