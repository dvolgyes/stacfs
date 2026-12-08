"""The values of one ``.env`` file (D30, §9.5)."""

import stat
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values
from loguru import logger


def envfile(path: Path) -> Mapping[str, str]:
    """Return the values that ``path`` sets, when it exists.

    The file is parsed, never executed or sourced, and nothing is exported;
    a value is taken as written, without substitution. A file that group or
    other users can read gives a warning.

    Args:
        path: The ``.env`` file.

    Returns:
        The names that have a value, with their values.
    """
    if not path.is_file():
        return {}
    if path.stat().st_mode & (stat.S_IRGRP | stat.S_IROTH):
        logger.warning("{} can be read by other users", path)
    values = dotenv_values(path, interpolate=False)
    return {name: value for name, value in values.items() if value is not None}
