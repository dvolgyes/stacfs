"""The assembly of a mount from its plan (§10, §13)."""

import os
import time
from contextlib import ExitStack, closing
from pathlib import Path

import click
from loguru import logger

from stacfs._vendor.mfusepy import fuse_invalidate_path
from stacfs.auth.cdse import Cdse
from stacfs.cli.categorized import categorized
from stacfs.cli.clients import clients
from stacfs.cli.credentials import DOWNLOAD, credentials
from stacfs.cli.data import data
from stacfs.cli.meta import meta
from stacfs.cli.plan import Plan
from stacfs.cli.sources import sources
from stacfs.cli.start import start
from stacfs.config.model import Config
from stacfs.data.pool import Pool
from stacfs.errorlog import ErrorLog
from stacfs.errors import StacError
from stacfs.fs.stacfs import Stacfs
from stacfs.invalid import Invalid
from stacfs.names.registry import Names
from stacfs.net.fetcher import Fetcher
from stacfs.net.lookup import lookup
from stacfs.net.reach import Reach
from stacfs.net.sender import Sender
from stacfs.nodes.mount import Mount
from stacfs.nodes.packed import Packed
from stacfs.products.tree import tree
from stacfs.providers.builtins import BUILTINS
from stacfs.results.registry import Results
from stacfs.search.queries import Queries
from stacfs.tally import Tally
from stacfs.watch import watch
from stacfs.zips.cache import ZipCache
from stacfs.zips.space import Space
from stacfs.zips.unzip import Unzip


def build(plan: Plan, work: Path, stack: ExitStack) -> Stacfs:
    """Create the clients, caches, and providers of a mount.

    When the Copernicus Data Space is enabled with an account, the first
    login happens here; a failure gives a warning and the mount continues.
    Each credential command runs here once; a failure stops the mount.

    Args:
        plan: The checked inputs.
        work: The directory of this mount, for ``spool/`` and ``zips/``.
        stack: Receives what must be closed at unmount.

    Returns:
        The FUSE operations; ``destroy`` closes ``stack``.

    Raises:
        click.ClickException: When a provider root cannot be used, or a
            credential command gives no token.
    """
    config = plan.config
    tally = Tally()
    specs = categorized(plan.specs, lookup)
    if isinstance(specs, Invalid):
        raise click.ClickException(specs.reason)
    made = clients((s.reach for s in specs), config, tally=tally, stack=stack)
    client = made[Reach.PUBLIC]
    renew = stack.enter_context(closing(Pool(2, "stacfs-renew")))
    cdse = Cdse(client, plan.account, margin=config.limits.lifetimes.margin, run=renew)
    found = start(
        credentials(
            config.credentials,
            specs,
            Sender(client, config.net, time.sleep),
            cdse,
            margin=config.limits.lifetimes.margin,
            run=renew,
        )
    )
    if isinstance(found, Invalid):
        raise click.ClickException(found.reason)
    fetchers, readers = data(made, found, config, work / "spool", stack, tally=tally)
    log = ErrorLog(providers=(s.name for s in specs))
    stack.callback(logger.remove, watch(log))
    providers = sources(
        specs,
        fetchers,
        config.limits,
        log,
        zips=plan.zips,
        rules=config.names,
        bands=config.bands,
        packed=Packed(
            tree(
                Fetcher(client, (), config.net).json, ttl=config.limits.lifetimes.meta
            ),
            _unzip(fetchers[Reach.PUBLIC], config, work / "zips", stack),
        ),
    )
    if plan.account and BUILTINS["cdse"] in specs:
        _login(cdse)
    return Stacfs(
        Mount(
            providers,
            Names(),
            readers,
            meta(config, providers, log, tally, zips=plan.zips),
            log,
            Results(
                config.limits.search,
                ttl=config.limits.lifetimes.result,
                run=stack.enter_context(closing(Pool(2, "stacfs-pages"))),
            ),
            Queries(most=config.limits.search.dirs),
        ),
        owner=(os.getuid(), os.getgid()),
        mtime=time.time_ns(),
        close=stack.close,
        invalidate=fuse_invalidate_path,
    )


def _unzip(fetcher: Fetcher, config: Config, root: Path, stack: ExitStack) -> Unzip:
    limits = config.limits.zips
    cache = ZipCache(
        Space(root, limits),
        lambda url, sink, window: fetcher.download(
            url, sink, window.stop - window.start, window=window
        ),
        jump=limits.jump,
        retries=config.net.retries,
    )
    found = Unzip(fetcher.read, cache, ttl=config.limits.lifetimes.meta)
    stack.callback(found.close)
    return found


def _login(cdse: Cdse) -> None:
    try:
        cdse.sign(DOWNLOAD)
    except StacError as error:
        logger.warning("{}; catalog access continues", error.message)
