"""The files of ``/.stac/`` (§3, D12)."""

import json
from collections.abc import Callable, Mapping
from functools import partial
from importlib.resources import files
from types import MappingProxyType

from stacfs.cli.listing import listing
from stacfs.config.model import Config
from stacfs.config.view import view
from stacfs.errorlog import ErrorLog
from stacfs.nodes.source import Source


def meta(
    config: Config, sources: Mapping[str, Source], log: ErrorLog, *, zips: bool
) -> Mapping[str, Callable[[], bytes]]:
    """Return the producers of ``config.json``, ``providers.json``, ``help.md``, and ``errors.log``.

    Args:
        config: The parsed configuration; served without secrets.
        sources: Directory name to provider.
        log: The error log of the mount.
        zips: Whether on-demand zips are shown (``--cdse-zip``).

    Returns:
        File name to its content producer; each call builds the current content.
    """
    settings = json.dumps(view(config) | {"cdse_zip": zips}, indent=2).encode()
    return MappingProxyType(
        {
            "config.json": partial(bytes, settings + b"\n"),
            "providers.json": partial(listing, sources),
            "help.md": files("stacfs.cli").joinpath("help.md").read_bytes,
            "errors.log": partial(_encoded, log),
        }
    )


def _encoded(log: ErrorLog) -> bytes:
    return log.text().encode()
