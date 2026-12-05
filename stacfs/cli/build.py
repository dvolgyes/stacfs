"""The assembly of a mount from its plan (§10, §13)."""

import os
import time
from contextlib import ExitStack
from importlib.metadata import version
from pathlib import Path

import httpx2
from loguru import logger

from stacfs._vendor.mfusepy import fuse_invalidate_path
from stacfs.auth.cdse import Cdse
from stacfs.cli.credentials import DOWNLOAD, credentials
from stacfs.cli.meta import meta
from stacfs.cli.plan import Plan
from stacfs.cli.sources import sources
from stacfs.data.blocks import Blocks
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.errorlog import ErrorLog
from stacfs.errors import StacError
from stacfs.fs.stacfs import Stacfs
from stacfs.names.registry import Names
from stacfs.net.fetcher import Fetcher
from stacfs.net.guard import Guard
from stacfs.net.transport import Guarded
from stacfs.nodes.mount import Mount
from stacfs.products.tree import tree
from stacfs.providers.builtins import BUILTINS
from stacfs.results.registry import Results
from stacfs.search.queries import Queries


def build(plan: Plan, spool: Path, stack: ExitStack) -> Stacfs:
    """Create the clients, caches, and providers of a mount.

    When the Copernicus Data Space is enabled with an account, the first
    login happens here; a failure gives a warning and the mount continues.

    Args:
        plan: The checked inputs.
        spool: The empty spool directory of this mount.
        stack: Receives what must be closed at unmount.

    Returns:
        The FUSE operations; ``destroy`` closes ``stack``.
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
    found = credentials(
        config.credentials, plan.specs, client, cdse, margin=lifetimes.margin
    )
    fetcher = Fetcher(client, found, config.net)
    log = ErrorLog()
    providers = sources(
        plan.specs,
        fetcher,
        config.limits,
        log,
        zips=plan.zips,
        rules=config.names,
        tree=tree(Fetcher(client, (), config.net).json, ttl=lifetimes.meta),
    )
    cache = config.limits.cache
    reader = Reader(
        fetcher,
        Blocks.sized(cache.blocks),
        Spool(spool, fetcher, size=cache.spool, largest=cache.largest),
        ttl=lifetimes.item,
    )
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


def _login(cdse: Cdse) -> None:
    try:
        cdse.sign(DOWNLOAD)
    except StacError as error:
        logger.warning("{}; catalog access continues", error.message)
