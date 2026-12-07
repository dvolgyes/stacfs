"""The fetcher, the spool, and the reader of a mount (§8.2, §9.4)."""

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
from stacfs.tally import Tally


def data(
    client: httpx2.Client,
    found: tuple[Credential, ...],
    config: Config,
    spooled: Path,
    stack: ExitStack,
    *,
    tally: Tally,
) -> tuple[Fetcher, Reader]:
    """Create the fetcher and the reader of asset data, around one spool.

    The fetcher puts whole bodies that a request got without asking into the
    spool, and the reader reads the spool, so the spool comes first.

    Args:
        client: The HTTP client.
        found: The credentials list.
        config: The parsed configuration.
        spooled: The spool directory.
        stack: Receives what must be closed at unmount.
        tally: Counts the use of the block cache.

    Returns:
        The fetcher and the reader.
    """
    cache = config.limits.cache
    lifetimes = config.limits.lifetimes
    spool = Spool(spooled, size=cache.spool, largest=cache.largest)
    fetcher = Fetcher(client, found, config.net, spill=spool.fill)
    reader = Reader(
        fetcher,
        Blocks.sized(cache.blocks, tally=tally),
        spool,
        ttl=lifetimes.item,
        failed=lifetimes.failure,
        workers=config.net.connections,
        run=stack.enter_context(closing(Pool(4, "stacfs-ahead"))),
    )
    stack.callback(reader.close)
    return fetcher, reader
