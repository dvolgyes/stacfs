"""The fixed files of a provider directory (§3)."""

from stacfs.clean import clean
from stacfs.nodes.source import Source
from stacfs.project.redacted import redacted
from stacfs.project.text import text

NAMES = ("catalog.json", "conformance.txt")


def rootfile(source: Source, name: str) -> bytes | None:
    """Return the content of the fixed file ``name``, or ``None`` when absent.

    ``conformance.txt`` exists only for a STAC API.
    """
    if name not in NAMES or (name != "catalog.json" and not source.spec.api):
        return None
    root = source.backend.root()
    if name == "catalog.json":
        return text(redacted(root))
    conforms = root.get("conformsTo")
    lines = (
        [c for c in conforms if isinstance(c, str)]
        if isinstance(conforms, list)
        else []
    )
    return "".join(f"{clean(c)}\n" for c in lines).encode()
