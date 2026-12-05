"""fsspec ``storage_options`` as a credential for object-store URLs (§9.4)."""

from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Storage:
    """Options of one fsspec filesystem for ``s3``, ``gs``, or ``az`` URLs.

    :ivar options: The ``storage_options``; may hold secrets.
    """

    options: Mapping[str, object] = field(repr=False)
