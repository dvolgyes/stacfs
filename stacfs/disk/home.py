"""The location of the cache directory (D35)."""

from collections.abc import Mapping
from pathlib import Path


def home(env: Mapping[str, str], user: Path) -> Path:
    """Return ``$XDG_CACHE_HOME/stacfs``, or ``~/.cache/stacfs`` without a usable value.

    The XDG Base Directory Specification ignores a value that is empty or
    not an absolute path.

    Args:
        env: The environment.
        user: The home directory of the user.

    Returns:
        The cache directory.
    """
    given = Path(env.get("XDG_CACHE_HOME") or ".")
    base = given if given.is_absolute() else user / ".cache"
    return base / "stacfs"
