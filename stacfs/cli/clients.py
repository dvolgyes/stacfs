"""The HTTP client of each provider category (§9.3)."""

from collections.abc import Iterable
from contextlib import ExitStack
from importlib.metadata import version

import httpx2

from stacfs.config.model import Config
from stacfs.net.reach import Reach
from stacfs.net.transport import Guarded
from stacfs.tally import Tally


def clients(
    used: Iterable[Reach], config: Config, *, tally: Tally, stack: ExitStack
) -> dict[Reach, httpx2.Client]:
    """Create an HTTP client for ``PUBLIC`` and for each category in ``used``.

    Each client has its own connection pools, so a connection that one
    category may use is never handed to another.

    Args:
        used: The categories of the providers.
        config: The parsed configuration.
        tally: Counts the requests of every client.
        stack: Receives the clients, to close them at unmount.

    Returns:
        The client of each category.
    """
    found: dict[Reach, httpx2.Client] = {}
    for reach in sorted({Reach.PUBLIC, *used}):
        client = httpx2.Client(
            transport=Guarded(reach, tally=tally),
            timeout=config.net.timeout,
            headers={"User-Agent": f"stacfs/{version('stacfs')}"},
            follow_redirects=False,
            trust_env=False,
        )
        stack.callback(client.close)
        found[reach] = client
    return found
