"""The files of ``/.stac/`` and ``/llms.txt`` (§3, D12)."""

import json
from collections.abc import Callable, Mapping
from functools import partial
from importlib.resources import files
from types import MappingProxyType

from stacfs.cli.listing import listing
from stacfs.cli.live import live
from stacfs.config.model import Config
from stacfs.config.view import view
from stacfs.errorlog import ErrorLog
from stacfs.nodes.source import Source
from stacfs.paths.reserved import LLMS, META
from stacfs.tally import Tally


def meta(
    config: Config,
    sources: Mapping[str, Source],
    log: ErrorLog,
    tally: Tally,
    *,
    zips: bool,
) -> Mapping[tuple[str, ...], Callable[[], bytes]]:
    """Return the producers of ``/llms.txt`` and of the files in ``/.stac``.

    Args:
        config: The parsed configuration; served without secrets.
        sources: Directory name to provider.
        log: The error log of the mount.
        tally: The live counts of the mount.
        zips: Whether on-demand zips are shown (``--cdse-zip``).

    Returns:
        Path segments to the content producer; each call builds the current
        content. The order is the listing order of each directory.
    """
    settings = json.dumps(view(config) | {"cdse_zip": zips}, indent=2).encode()
    guide = files("stacfs.cli").joinpath(LLMS).read_text() + live(
        config, sources, zips=zips
    )
    return MappingProxyType(
        {
            (LLMS,): partial(bytes, guide.encode()),
            (META, "config.json"): partial(bytes, settings + b"\n"),
            (META, "providers.json"): partial(listing, sources),
            (META, "errors.log"): partial(_encoded, log),
            (META, "stats.json"): tally.json,
        }
    )


def _encoded(log: ErrorLog) -> bytes:
    return log.text().encode()
