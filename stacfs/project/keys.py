"""One file per key of a JSON object (§7 rule 2)."""

from collections.abc import Mapping

from stacfs.names.registry import Names
from stacfs.project.redacted import redacted
from stacfs.project.text import text


def keys(
    doc: Mapping[str, object], taken: frozenset[str], names: Names
) -> dict[str, bytes]:
    """Return the file name and content of each key of ``doc``.

    A scalar becomes ``{key}``, an array or object ``{key}.json``. A name in
    ``taken`` belongs to an entry that wins (§4.2); of two keys with one name,
    the first wins. A key that loses stays readable in the full JSON file.

    Args:
        doc: A JSON object.
        taken: The names of the entries that win over keys.
        names: Encodes the keys and remembers shortened names.

    Returns:
        File name to content, in key order.
    """
    out: dict[str, bytes] = {}
    for key, value in doc.items():
        name = names.name(key)
        if isinstance(value, dict | list):
            name = f"{name}.json"
        if name not in taken and name not in out:
            out[name] = text(redacted(value, key=key))
    return out
