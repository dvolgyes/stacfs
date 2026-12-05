"""Directory names of collections: encoded IDs, or titles where allowed (D33)."""

import re
from collections import Counter
from collections.abc import Sequence

from stacfs.names.encode import encode
from stacfs.providers.naming import Naming

_TITLE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def naming(collections: Sequence[dict[str, object]], *, titles: bool) -> Naming:
    """Return the directory names of ``collections``.

    Without ``titles`` each name is the encoded ID. With ``titles`` a title
    that is unique among the collections and matches the title pattern is the
    name; another collection keeps its encoded ID, and a note names it. A
    title that equals another collection's encoded ID is not used either.

    Args:
        collections: Collection documents with string IDs, unique by ID.
        titles: Whether titles name the directories.

    Returns:
        The names.
    """
    given = {
        cid: c.get("title") for c in collections if isinstance(cid := c.get("id"), str)
    }
    counts = Counter(t for t in given.values() if isinstance(t, str))
    taken = {encode(cid) for cid in given}
    usable = {
        cid
        for cid, title in given.items()
        if titles and _usable(cid, title, counts, taken)
    }
    names = {cid: str(given[cid]) if cid in usable else encode(cid) for cid in given}
    notes = tuple(
        f"collection {cid}: title {given[cid]!r} is not a usable name"
        for cid in given
        if titles and cid not in usable
    )
    return Naming(names, {n: c for c, n in names.items()}, notes)


def _usable(cid: str, title: object, counts: Counter[str], taken: set[str]) -> bool:
    if not isinstance(title, str) or _TITLE.fullmatch(title) is None:
        return False
    return counts[title] == 1 and (title not in taken or title == cid)
