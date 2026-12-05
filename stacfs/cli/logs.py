"""The log sinks of the command line."""

import sys
from pathlib import Path

from loguru import logger


def logs(logfile: Path | None, level: str) -> None:
    """Send log lines to stderr, and to ``logfile`` when given.

    Tracebacks show no variable values, because a value can be a secret.

    Args:
        logfile: The log file, if any.
        level: The lowest level written, such as ``INFO``.
    """
    logger.remove()
    sinks = [sys.stderr] if logfile is None else [sys.stderr, logfile]
    for sink in sinks:
        logger.add(sink, level=level.upper(), backtrace=False, diagnose=False)
