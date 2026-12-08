"""Warnings and errors of the process, kept in the error log of the mount (§12)."""

from loguru import logger

from stacfs.errorlog import KEPT, ErrorLog


def watch(log: ErrorLog) -> int:
    """Keep each logged warning and error in ``log``, whatever the log level.

    A detached mount without a log file has no other place for them. A
    line that ``log`` itself logs is already kept, so it is not kept twice.

    Args:
        log: The error log of the mount.

    Returns:
        The id of the sink, for ``logger.remove``.
    """
    return logger.add(
        lambda line: log.note(line.record["message"]),
        level="WARNING",
        filter=lambda record: KEPT not in record["extra"],
        format="{message}",
    )
