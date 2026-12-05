"""Page directory names: exactly 4 digits, ``0001``-``9999`` (§5.6)."""

import re

_PAGE = re.compile(r"\d{4}")


def page(text: str) -> int | None:
    """Return the number of a page name, or ``None`` for another name."""
    if not _PAGE.fullmatch(text) or text == "0000":
        return None
    return int(text)
