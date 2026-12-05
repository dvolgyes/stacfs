"""Everything that resolves nodes needs (§10)."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from stacfs.data.reader import Reader
from stacfs.errorlog import ErrorLog
from stacfs.names.registry import Names
from stacfs.nodes.source import Source


@dataclass(frozen=True)
class Mount:
    """The state shared by all callbacks of one mount.

    :ivar sources: Provider directory name to provider.
    :ivar names: Encodes and decodes catalog names.
    :ivar reader: Reads asset data.
    :ivar meta: File name in ``/.stac`` to its content producer.
    :ivar log: The error log of the mount (D12).
    :ivar zips: Whether on-demand zips are shown (``--cdse-zip``, D36).
    """

    sources: Mapping[str, Source]
    names: Names
    reader: Reader
    meta: Mapping[str, Callable[[], bytes]]
    log: ErrorLog
    zips: bool = False
