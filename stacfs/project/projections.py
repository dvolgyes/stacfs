"""The projected files of cached documents, computed once each (§7, §13)."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import partial
from types import MappingProxyType

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.names.registry import Names
from stacfs.project.files import files
from stacfs.project.level import Level

PROJECTED = 16 << 20

type Key = tuple[int, str, frozenset[str]]
type Held = tuple[Mapping[str, object], Mapping[str, bytes]]


@dataclass(eq=False)
class Projections:
    """The files of each document of one provider, by document identity.

    A document from the object cache stays the same object for its lifetime,
    so each lookup below it reuses one projection instead of encoding the
    document again. Each entry keeps its document alive: while the entry
    exists, no other object can have the ``id`` in its key. Documents are
    never changed after parsing, and one mount uses one :class:`Names`.

    :ivar weight: Most projected bytes kept; the least recently used go first.
    :ivar _memo: Identity, kind, and taken names to the document and its files.
    """

    weight: int = PROJECTED
    _memo: Memo[Key, Held] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        """Create the empty cache."""
        self._memo = Memo(Bound(weight=self.weight), weigh=_weight)

    def files(
        self,
        doc: Mapping[str, object],
        level: Level,
        names: Names,
        *,
        taken: frozenset[str] = frozenset(),
    ) -> Mapping[str, bytes]:
        """Return the read-only result of :func:`files` for ``doc``."""
        load = partial(_project, doc, level, names, taken)
        return self._memo.get((id(doc), level.doc, taken), load)[1]


def _project(
    doc: Mapping[str, object], level: Level, names: Names, taken: frozenset[str]
) -> Held:
    return doc, MappingProxyType(files(doc, level, names, taken=taken))


def _weight(held: Held) -> int:
    return sum(map(len, held[1].values()))
