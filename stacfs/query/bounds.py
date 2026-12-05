"""The constraints of a query that AND intersects (§6.5)."""

from dataclasses import dataclass
from typing import Self

from stacfs.query.box import Box
from stacfs.query.span import Span


@dataclass(frozen=True)
class Bounds:
    """Allowed names and extents; ``None`` allows everything.

    :ivar collections: Allowed collections.
    :ivar ids: Allowed item IDs.
    :ivar bbox: The spatial extent.
    :ivar span: The temporal extent.
    """

    collections: frozenset[str] | None = None
    ids: frozenset[str] | None = None
    bbox: Box | None = None
    span: Span | None = None

    @property
    def empty(self) -> bool:
        """Whether nothing can match: an empty set, box, or interval."""
        return (
            frozenset() in (self.collections, self.ids)
            or (self.bbox is not None and self.bbox.empty)
            or (self.span is not None and self.span.empty)
        )

    def __and__(self, other: Self) -> Self:
        """Return the intersection of each constraint."""
        return type(self)(
            _meet(self.collections, other.collections),
            _meet(self.ids, other.ids),
            _meet(self.bbox, other.bbox),
            _meet(self.span, other.span),
        )

    def canonical(self) -> dict[str, object]:
        """Return the canonical JSON of the given constraints."""
        out: dict[str, object] = {}
        if self.collections is not None:
            out["collections"] = sorted(self.collections)
        if self.ids is not None:
            out["ids"] = sorted(self.ids)
        if self.bbox is not None:
            out["bbox"] = self.bbox.as_json()
        if self.span is not None:
            out["datetime"] = self.span.text()
        return out


def _meet[T: (Box, Span, frozenset[str])](a: T | None, b: T | None) -> T | None:
    if a is None:
        return b
    return a if b is None else a & b
