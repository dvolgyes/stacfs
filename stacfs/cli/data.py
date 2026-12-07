"""The fetchers, the spool, and the readers of a mount (§8.2, §9.3, §9.4)."""

from collections.abc import Mapping
from contextlib import ExitStack, closing
from pathlib import Path

import httpx2

from stacfs.auth.credential import Credential
from stacfs.config.model import Config
from stacfs.data.blocks import Blocks
from stacfs.data.pool import Pool
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.net.fetcher import Fetcher
from stacfs.net.hosts import Hosts
from stacfs.net.reach import Reach
from stacfs.tally import Tally


def data(
    clients: Mapping[Reach, httpx2.Client],
    found: tuple[Credential, ...],
    config: Config,
    spooled: Path,
    stack: ExitStack,
    *,
    tally: Tally,
) -> tuple[dict[Reach, Fetcher], dict[Reach, Reader]]:
    """Create a fetcher and a reader per provider category, around one spool.

    The fetchers put whole bodies that a request got without asking into the
    spool, and the readers read the spool, so the spool comes first. The
    fetchers share the per-host limits, so a limit holds across categories.
    The readers share the block cache and the spool, which are keyed by URL: a
    URL that a provider of one category has read can be served from them to
    a provider of another category, without a connection (§9.6).

    Args:
        clients: The HTTP client of each provider category in use.
        found: The credentials list.
        config: The parsed configuration.
        spooled: The spool directory.
        stack: Receives what must be closed at unmount.
        tally: Counts the use of the block cache.

    Returns:
        The fetcher and the reader of each category.
    """
    cache = config.limits.cache
    lifetimes = config.limits.lifetimes
    spool = Spool(spooled, size=cache.spool, largest=cache.largest)
    hosts = Hosts(config.net.connections, config.net.hosts)
    fetchers = {
        r: Fetcher(c, found, config.net, spill=spool.fill, hosts=hosts)
        for r, c in clients.items()
    }
    blocks = Blocks.sized(cache.blocks, tally=tally)
    run = stack.enter_context(closing(Pool(4, "stacfs-ahead")))
    readers = {
        r: Reader(
            f,
            blocks,
            spool,
            ttl=lifetimes.item,
            failed=lifetimes.failure,
            workers=config.net.connections,
            run=run,
        )
        for r, f in fetchers.items()
    }
    for reader in readers.values():
        stack.callback(reader.close)
    return fetchers, readers
