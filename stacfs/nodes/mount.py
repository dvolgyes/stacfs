"""Everything that resolves nodes needs (§10)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from stacfs.data.reader import Reader
from stacfs.errorlog import ErrorLog
from stacfs.names.registry import Names
from stacfs.nodes.source import Source
from stacfs.results.registry import Results
from stacfs.search.queries import Queries


@dataclass(frozen=True)
class Mount:
    """The state shared by all callbacks of one mount.

    :ivar sources: Provider directory name to provider.
    :ivar names: Encodes and decodes catalog names.
    :ivar reader: Reads asset data.
    :ivar meta: Path of a mount file (``/llms.txt``, ``/.stac/*``) to its content
        producer.
    :ivar log: The error log of the mount (D12).
    :ivar results: The result sets of queries and collection listings (§5).
    :ivar queries: The registered written-form query directories (§6.3).
    """

    sources: Mapping[str, Source]
    names: Names
    reader: Reader
    meta: Mapping[tuple[str, ...], Callable[[], bytes]]
    log: ErrorLog
    results: Results
    queries: Queries
