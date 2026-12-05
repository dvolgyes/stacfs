"""One trusted asset rename rule (§8.1)."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    """A rule from a built-in provider record or the config.

    :ivar key: Full match on the asset key; its named groups are template fields.
    :ivar name: The template of the file name; fields are checked by ``fields``.
    :ivar provider: Glob on the encoded provider name.
    :ivar collection: Glob on the encoded collection name.
    """

    key: re.Pattern[str]
    name: str
    provider: str = "*"
    collection: str = "*"
