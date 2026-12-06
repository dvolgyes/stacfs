"""The assembly of a mount from its plan (§10, §13)."""

import os
import time
from contextlib import ExitStack, closing
from importlib.metadata import version
from pathlib import Path

import click
import httpx2
from loguru import logger

from stacfs._vendor.mfusepy import fuse_invalidate_path
from stacfs.auth.cdse import Cdse
from stacfs.cli.credentials import DOWNLOAD, credentials
from stacfs.cli.meta import meta
from stacfs.cli.plan import Plan
from stacfs.cli.sources import sources
from stacfs.cli.start import start
from stacfs.config.model import Config
from stacfs.data.blocks import Blocks
from stacfs.data.pool import Pool
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.errorlog import ErrorLog
from stacfs.errors import StacError
from stacfs.fs.stacfs import Stacfs
from stacfs.invalid import Invalid
from stacfs.names.registry import Names
from stacfs.net.fetcher import Fetcher
from stacfs.net.guard import Guard
from stacfs.net.transport import Guarded
from stacfs.nodes.mount import Mount
from stacfs.nodes.packed import Packed
from stacfs.products.tree import tree
from stacfs.providers.builtins import BUILTINS
from stacfs.results.registry import Results
from stacfs.search.queries import Queries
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
        click.ClickException: When a credential command gives no token.
    """
    config = plan.config
    lifetimes = config.limits.lifetimes
    client = httpx2.Client(
        transport=Guarded(Guard(config.private)),
        timeout=config.net.timeout,
        headers={"User-Agent": f"stacfs/{version('stacfs')}"},
        follow_redirects=False,
        trust_env=False,
    )
    stack.callback(client.close)
    cdse = Cdse(client, plan.account, margin=lifetimes.margin)
    found = start(
        credentials(
            config.credentials, plan.specs, client, cdse, margin=lifetimes.margin
        )
    )
    if isinstance(found, Invalid):
        raise click.ClickException(found.reason)
    fetcher = Fetcher(client, found, config.net)
    log = ErrorLog()
    providers = sources(
        plan.specs,
        fetcher,
        config.limits,
        log,
        zips=plan.zips,
        rules=config.names,
        bands=config.bands,
        packed=Packed(
            tree(Fetcher(client, (), config.net).json, ttl=lifetimes.meta),
            _unzip(fetcher, config, work / "zips", stack),
        ),
    )
    cache = config.limits.cache
    reader = Reader(
        fetcher,
        Blocks.sized(cache.blocks),
        Spool(work / "spool", fetcher, size=cache.spool, largest=cache.largest),
        ttl=lifetimes.item,
        failed=lifetimes.failure,
        workers=config.net.connections,
        run=stack.enter_context(closing(Pool(4, "stacfs-ahead"))),
    )
    stack.callback(reader.close)
    results = Results(config.limits.search, ttl=lifetimes.result)
    mount = Mount(
        providers,
        Names(),
        reader,
        meta(config, providers, log, zips=plan.zips),
        log,
        results,
        Queries(most=config.limits.search.dirs),
    )
    if plan.account and BUILTINS["cdse"] in plan.specs:
        _login(cdse)
    return Stacfs(
        mount,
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
