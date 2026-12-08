"""The values of the ``.env`` files of a directory (D30, §9.5)."""

from collections.abc import Mapping
from pathlib import Path

from stacfs.cli.envfile import envfile


def envfiles(cwd: Path) -> tuple[Mapping[str, str], ...]:
    """Return the values of ``.env.local``, then of ``.env``, of one directory.

    Parent directories are not searched.

    Args:
        cwd: The directory.

    Returns:
        One mapping per file, the file that wins first.
    """
    return (envfile(cwd / ".env.local"), envfile(cwd / ".env"))
