"""Directory names of the collections of a provider (§4.2, D33)."""

from stacfs.nodes.mount import Mount
from stacfs.nodes.source import Source
from stacfs.providers.titles import naming


def dirnames(mount: Mount, source: Source) -> dict[str, str]:
    """Return collection ID to directory name, in source order.

    Unusable titles go to the error log.

    Args:
        mount: The mount state.
        source: The provider.

    Returns:
        The names.
    """
    colls = source.backend.collections()
    if source.spec.titles:
        found = naming(colls, titles=True)
        for note in found.notes:
            mount.log.add(source.spec.name, note)
        return found.names.copy()
    return {
        c: mount.names.name(c)
        for doc in colls
        if isinstance(c := doc.get("id"), str) and c
    }
