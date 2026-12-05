"""Relative symlink targets (§4.3)."""

from pathlib import PurePosixPath


def target(link: str, canonical: str) -> str:
    """Return the relative target from the symlink ``link`` to ``canonical``."""
    parent = PurePosixPath(link).parent
    return str(PurePosixPath(canonical).relative_to(parent, walk_up=True))
