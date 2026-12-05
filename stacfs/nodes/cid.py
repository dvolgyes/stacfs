"""The collection ID of a collection directory name (§4.2, D33)."""

from stacfs.nodes.mount import Mount
from stacfs.nodes.source import Source
from stacfs.providers.titles import naming


def cid(mount: Mount, source: Source, name: str) -> str | None:
    """Return the ID of the collection that ``name`` names, or ``None``."""
    if source.spec.titles:
        return naming(source.backend.collections(), titles=True).ids.get(name)
    return mount.names.decode(name)
