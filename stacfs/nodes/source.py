"""One enabled provider at run time (§3.1)."""

from dataclasses import dataclass

from stacfs.backends.protocol import Backend
from stacfs.providers.spec import Spec


@dataclass(frozen=True)
class Source:
    """A provider record and the cached backend that serves it.

    :ivar spec: The provider record.
    :ivar backend: The backend, behind the object cache.
    :ivar alternate: The alternate href key to read data from, such as
        ``https`` for the Copernicus Data Space with a login (§9.2).
    :ivar zips: Whether on-demand zips are shown (``--cdse-zip``, D36).
    """

    spec: Spec
    backend: Backend
    alternate: str | None = None
    zips: bool = False
