"""The files of one object directory (§7)."""

from collections.abc import Mapping

from stacfs.names.registry import Names
from stacfs.project.keys import keys
from stacfs.project.level import Level
from stacfs.project.redacted import redacted
from stacfs.project.text import text


def files(
    doc: Mapping[str, object],
    level: Level,
    names: Names,
    *,
    taken: frozenset[str] = frozenset(),
) -> dict[str, bytes]:
    """Return the full JSON file and one file per key that is not nested.

    Args:
        doc: The object.
        level: The layout of its directory.
        names: Encodes the keys.
        taken: More names that win over keys, such as asset data files.

    Returns:
        File name to content: the full JSON file first, then the keys.
    """
    flat = {k: v for k, v in doc.items() if k not in level.nested}
    full = {level.doc: text(redacted(dict(doc)))}
    return full | keys(flat, level.fixed | taken, names)
