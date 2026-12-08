"""Warnings and errors of the process, for the error log of the mount (§12)."""

from collections.abc import Callable

from loguru import logger

from stacfs.errorlog import KEPT, ErrorLog
from stacfs.watch import watch


def early() -> Callable[[ErrorLog], int]:
    """Collect each logged warning and error until an error log takes them.

    Returns:
        A function for one call. It gives the error log the collected
        lines with their times, then lets the log watch the later ones;
        it returns the id of that sink, for ``logger.remove``.
    """
    notes: list[tuple[float, str]] = []
    sink = logger.add(
        lambda line: notes.append(
            (line.record["time"].timestamp(), line.record["message"])
        ),
        level="WARNING",
        filter=lambda record: KEPT not in record["extra"],
        format="{message}",
    )

    def keep(log: ErrorLog) -> int:
        """Give ``log`` the collected lines, then let it watch the later ones."""
        logger.remove(sink)
        for at, message in notes:
            log.note(message, at=at)
        return watch(log)

    return keep
