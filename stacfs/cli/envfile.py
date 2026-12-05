"""The CDSE login values of one ``.env`` file (D30)."""

import stat
from collections.abc import Mapping
from pathlib import Path

from dotenv import dotenv_values
from loguru import logger

from stacfs.auth.sources import PASSWORD, USER


def envfile(path: Path) -> Mapping[str, str | None]:
    """Return ``CDSE_USERNAME`` and ``CDSE_PASSWORD`` from ``path``, when it exists.

    The file is parsed, never executed or sourced, and nothing is exported;
    other names are ignored. A file that group or other users can read gives
    a warning.

    Args:
        path: The ``.env`` file.

    Returns:
        The values of the two names that the file sets.
    """
    if not path.is_file():
        return {}
    if path.stat().st_mode & (stat.S_IRGRP | stat.S_IROTH):
        logger.warning("{} can be read by other users", path)
    values = dotenv_values(path, interpolate=False)
    return {name: values[name] for name in (USER, PASSWORD) if name in values}
