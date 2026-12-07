"""The log sinks of the command line."""

import sys
from pathlib import Path
from typing import TextIO

from loguru import logger


def logs(logfile: Path | None, level: str) -> int:
    """Send log lines to stderr, and to ``logfile`` when given.

    Tracebacks show no variable values, because a value can be a secret.

    Args:
        logfile: The log file, if any.
        level: The lowest level written, such as ``INFO``.

    Returns:
        The id of the stderr sink, so that a detached mount can remove it.
    """
    logger.remove()
    if logfile is not None:
        _add(logfile, level)
    return _add(sys.stderr, level)


def _add(sink: Path | TextIO, level: str) -> int:
    return logger.add(sink, level=level.upper(), backtrace=False, diagnose=False)
