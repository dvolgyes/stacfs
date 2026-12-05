"""One entry of the ``credentials`` list (§9.2)."""

from dataclasses import dataclass

from stacfs.auth.scheme import Auth
from stacfs.auth.storage import Storage


@dataclass(frozen=True)
class Credential:
    """A credential and the URL prefix it is sent to.

    :ivar match: The URL prefix; its host may start with ``*.`` for ``https``.
    :ivar auth: What the credential adds to a request.
    :ivar insecure: Whether it may be sent over ``http``.
    """

    match: str
    auth: Auth | Storage
    insecure: bool = False
