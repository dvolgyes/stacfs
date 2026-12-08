"""The named options of the ``stacfs`` command (§3.1)."""

from pathlib import Path

from stacfs.cli.copernicus import Copernicus


class Options(Copernicus):
    """The values of the named options; the provider flags come separately.

    :ivar config: The config file, if any.
    :ivar maps: The ``--map`` values, ``NAME=TARGET``.
    :ivar dot_env: Whether ``.env.local`` and ``.env`` are read.
    :ivar cache_dir: The disk cache directory, if given.
    :ivar foreground: Whether the mount stays in the foreground.
    :ivar debug_fuse: Whether libfuse prints each request.
    :ivar logfile: The log file, if any.
    :ivar loglevel: The lowest level logged.
    """

    config: Path | None
    maps: tuple[str, ...]
    dot_env: bool
    cache_dir: Path | None
    foreground: bool
    debug_fuse: bool
    logfile: Path | None
    loglevel: str
