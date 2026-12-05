"""The named options of the ``stacfs`` command (§3.1)."""

from pathlib import Path
from typing import TypedDict


class Options(TypedDict):
    """The values of the named options; the provider flags come separately.

    :ivar config: The config file, if any.
    :ivar maps: The ``--map`` values, ``NAME=TARGET``.
    :ivar cdse_user: The Copernicus Data Space username, if given.
    :ivar cdse_pass: The Copernicus Data Space password, if given.
    :ivar cdse_zip: Whether the on-demand product zips are shown.
    :ivar cache_dir: The disk cache directory, if given.
    :ivar foreground: Whether the mount stays in the foreground.
    :ivar debug_fuse: Whether libfuse prints each request.
    :ivar logfile: The log file, if any.
    :ivar loglevel: The lowest level logged.
    """

    config: Path | None
    maps: tuple[str, ...]
    cdse_user: str | None
    cdse_pass: str | None
    cdse_zip: bool
    cache_dir: Path | None
    foreground: bool
    debug_fuse: bool
    logfile: Path | None
    loglevel: str
