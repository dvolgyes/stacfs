"""One enabled provider at run time (§3.1)."""

from dataclasses import dataclass, field

from stacfs.assets.rule import Rule
from stacfs.backends.protocol import Backend
from stacfs.products.tree import Lister
from stacfs.project.projections import Projections
from stacfs.providers.spec import Spec


@dataclass(frozen=True)
class Source:
    """A provider record and the cached backend that serves it.

    :ivar spec: The provider record.
    :ivar backend: The backend, behind the object cache.
    :ivar alternate: The alternate href key to read data from, such as
        ``https`` for the Copernicus Data Space with a login (§9.2).
    :ivar zips: Whether on-demand zips are shown (``--cdse-zip``, D36).
    :ivar rules: The asset rename rules of the config, tried before those of
        ``spec`` (§8.1).
    :ivar projections: The projected files of the documents of ``backend`` (§13).
    :ivar tree: Loads unpacked product trees, for the Copernicus Data Space (§8.7).
    """

    spec: Spec
    backend: Backend
    alternate: str | None = None
    zips: bool = False
    rules: tuple[Rule, ...] = ()
    projections: Projections = field(default_factory=Projections, compare=False)
    tree: Lister | None = field(default=None, compare=False)
