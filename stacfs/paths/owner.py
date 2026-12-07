"""The provider that a mount path belongs to (§12)."""

from stacfs.query.segment import Segment


def owner(path: str, providers: frozenset[str]) -> str | None:
    """Return the provider of ``path``, or ``None`` when it has none.

    Query segments may come before the provider, at the root (§4.1).

    Args:
        path: A mount path.
        providers: The names of the providers.

    Returns:
        The provider name.
    """
    for part in path.split("/"):
        if part and not Segment.match(part):
            return part if part in providers else None
    return None
