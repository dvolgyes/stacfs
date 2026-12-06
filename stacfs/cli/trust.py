"""Warnings about where a credential command comes from (§9.2)."""

import os
import stat
from pathlib import Path

from loguru import logger

from stacfs.auth.command import Command
from stacfs.config.entry import Entry
from stacfs.net.redact import redact


def trust(path: Path, entries: tuple[Entry, ...]) -> None:
    """Warn when someone other than the operator can choose a credential command.

    The mount continues: a config file that another user owns or that
    group or other users can write, and a program name without a directory,
    which ``PATH`` resolves, each give a warning.

    Args:
        path: The config file.
        entries: Its credentials.
    """
    programs = {e.match: e.auth.argv[0] for e in entries if isinstance(e.auth, Command)}
    if not programs:
        return
    info = path.stat()
    if info.st_uid != os.getuid() or info.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
        logger.warning(
            "{} has a credential command, and other users can change the file",
            path,
        )
    for match, program in programs.items():
        if not Path(program).is_absolute():
            logger.warning(
                "the credential command for {} is found through PATH; "
                "give its absolute path",
                redact(match),
            )
