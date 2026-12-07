"""The run-time providers of a mount, each behind the object cache (§3.1, §13)."""

from collections.abc import Mapping
from dataclasses import replace
from functools import partial

from stacfs.assets.rule import Rule
from stacfs.backends.api import Api
from stacfs.backends.cached import Cached
from stacfs.backends.detect import Detected
from stacfs.backends.protocol import Backend
from stacfs.backends.static import Static
from stacfs.config.limits import Limits
from stacfs.errorlog import ErrorLog
from stacfs.net.fetcher import Fetcher
from stacfs.net.reach import Reach
from stacfs.nodes.packed import Packed
from stacfs.nodes.source import Source
from stacfs.providers.builtins import BUILTINS
from stacfs.providers.spec import Spec
from stacfs.vrt.fill import Fill


def sources(
    specs: tuple[Spec, ...],
    fetchers: Mapping[Reach, Fetcher],
    limits: Limits,
    log: ErrorLog,
    *,
    zips: bool,
    rules: tuple[Rule, ...] = (),
    bands: tuple[Fill, ...] = (),
    packed: Packed | None = None,
) -> dict[str, Source]:
    """Return the providers by directory name.

    A built-in provider is an API; a mapped provider is detected on first
    access. The Copernicus Data Space reads data through its HTTPS alternate
    hrefs, so that a read without a login fails with ``EACCES`` (§9.2).
    Only the Copernicus Data Space gets the product tree, and only MET
    Norway NBS gets the zip directories (§8.7).

    Args:
        specs: The enabled providers.
        fetchers: The fetcher of each provider category (§9.3).
        limits: Cache lifetimes and scan limits.
        log: The error log of the mount.
        zips: Whether the Copernicus Data Space shows on-demand zips.
        rules: The asset rename rules of the config, for every provider.
        bands: The band table of the config, before each built-in table.
        packed: The loaders of packed product directories (§8.7).

    Returns:
        Directory name to provider.
    """
    cdse = BUILTINS["cdse"]
    loaders = packed or Packed()
    shown = {
        cdse: Packed(tree=loaders.tree),
        BUILTINS["nbs"]: Packed(unzip=loaders.unzip),
    }
    return {
        spec.name: Source(
            replace(spec, bands=(*bands, *spec.bands)),
            Cached(
                _backend(spec, fetchers[spec.reach], limits, log),
                limits.lifetimes,
            ),
            "https" if spec == cdse else None,
            zips=zips and spec == cdse,
            rules=rules,
            packed=shown.get(spec, Packed()),
        )
        for spec in specs
    }


def _backend(spec: Spec, fetcher: Fetcher, limits: Limits, log: ErrorLog) -> Backend:
    note = partial(log.add, f"/{spec.name}")
    ttl = limits.lifetimes.meta
    api = partial(Api, fetcher, ttl=ttl, log=note)
    if spec.api and isinstance(spec.target, str):
        return api(spec.target)
    static = partial(Static, fetcher, ttl=ttl, scan=limits.search.scan, log=note)
    return Detected(spec.target, api, static, ttl=ttl)
