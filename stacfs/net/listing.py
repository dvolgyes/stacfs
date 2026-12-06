"""One object listing of an Azure Blob container or S3 bucket (§8.3)."""

from collections.abc import Mapping
from dataclasses import dataclass

LIMIT = 2 << 20
MOST = 1000


@dataclass(frozen=True)
class Listing:
    """One object listing, and the objects whose sizes it can give.

    :ivar url: The listing request.
    :ivar root: The container or bucket; a refusal holds for all of it.
    :ivar names: Object name to the URL that the caller asked for.
    """

    url: str
    root: str
    names: Mapping[str, str]
