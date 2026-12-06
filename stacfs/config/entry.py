"""A credential as configured, before the mount builds its signer (§9.2)."""

from dataclasses import dataclass

from stacfs.auth.command import Command
from stacfs.auth.header import Header
from stacfs.auth.storage import Storage
from stacfs.config.pc import Pc


@dataclass(frozen=True)
class Entry:
    """One ``credentials`` entry.

    :ivar match: The URL prefix.
    :ivar auth: The credential.
    :ivar insecure: Whether it may be sent over ``http`` (``allow_insecure``).
    """

    match: str
    auth: Header | Storage | Pc | Command
    insecure: bool = False
