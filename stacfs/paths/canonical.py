"""The grammar of paths without query segments (§3, §4.1)."""

from stacfs.paths.paged import paged
from stacfs.paths.reserved import LLMS, META, NEXT, PAGES


def canonical(raw: tuple[str, ...], providers: frozenset[str]) -> bool:
    """Return whether segments without query segments can name an object.

    The check is structural; whether the object exists needs the catalogs.
    """
    if not raw:
        return True
    if raw[0] == LLMS:
        return len(raw) == 1
    if raw[0] == META:
        return len(raw) <= 2
    if raw[0] not in providers:
        return False
    return len(raw) < 3 or raw[2] not in {NEXT, PAGES} or paged(raw[2:])
