"""The result files of a query directory (§5.2)."""

import json
from collections.abc import Callable
from types import MappingProxyType

from stacfs.nodes.blob import Blob
from stacfs.results.context import context
from stacfs.results.count import count
from stacfs.results.geojson import geojson
from stacfs.results.outcome import Outcome
from stacfs.results.status import status
from stacfs.results.tsv import tsv

_RUN = MappingProxyType(
    {
        "count.txt": count,
        "context.json": context,
        "results.tsv": tsv,
        "results.geojson": geojson,
    }
)


def resultfile(name: str, outcome: Callable[[bool], Outcome]) -> Blob:
    """Return a result file; ``filter.json`` and ``status.json`` execute nothing.

    Args:
        name: The file name, one of ``RESULT_FILES``.
        outcome: Returns the snapshots, executed when its argument is true.

    Returns:
        The file; the failure of an ``error`` state raises.
    """
    if name == "filter.json":
        body = outcome(False).query.search_body()
        return Blob((json.dumps(body, indent=2) + "\n").encode())
    if name == "status.json":
        return Blob(status(outcome(False)))
    return Blob(_RUN[name](outcome(True)))
