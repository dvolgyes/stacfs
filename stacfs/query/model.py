"""The query model: an immutable item filter, its AND, and its renderings (§6.5)."""

import hashlib
import json
from dataclasses import dataclass, field
from typing import Self

from stacfs.compact import dumps
from stacfs.query.bounds import Bounds
from stacfs.query.filter import Filter

type Pairs = tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Query:
    """An immutable item filter.

    :ivar bounds: Allowed collections, item IDs, and extents.
    :ivar filters: Path-form property comparisons, sorted.
    :ivar cql2: ``(language, text)`` pairs of written filters, sorted.
    :ivar sortby: ``(field, direction)`` pairs.
    :ivar limit: The largest number of results.
    :ivar extra: ``(key, canonical JSON)`` of ``intersects``, ``query``, ``fields``.
    :ivar conflicts: Why the filter cannot be evaluated, sorted.
    """

    bounds: Bounds = field(default_factory=Bounds)
    filters: tuple[Filter, ...] = ()
    cql2: Pairs = ()
    sortby: Pairs = ()
    limit: int | None = None
    extra: Pairs = ()
    conflicts: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        """Whether the filter is known to match nothing; this is not an error."""
        return self.bounds.empty

    @property
    def conflict(self) -> str | None:
        """The first reason the filter cannot be evaluated, if any."""
        return self.conflicts[0] if self.conflicts else None

    def __and__(self, other: Self) -> Self:
        """Return the AND of two filters.

        A second ``sortby``, ``intersects``, or ``fields`` is a conflict.
        """
        extra = (*self.extra, *other.extra)
        conflicts = {*self.conflicts, *other.conflicts}
        if self.sortby and other.sortby:
            conflicts.add("sortby given twice")
        keys = [k for k, _ in extra]
        conflicts.update(
            f"{k} given twice" for k in ("intersects", "fields") if keys.count(k) > 1
        )
        limits = [x for x in (self.limit, other.limit) if x is not None]
        return type(self)(
            bounds=self.bounds & other.bounds,
            filters=tuple(sorted({*self.filters, *other.filters}, key=Filter.order)),
            cql2=tuple(sorted({*self.cql2, *other.cql2})),
            sortby=self.sortby or other.sortby,
            limit=min(limits, default=None),
            extra=tuple(sorted(set(extra))),
            conflicts=tuple(sorted(conflicts)),
        )

    def canonical(self) -> dict[str, object]:
        """Return the canonical JSON form; a query name is not part of it."""
        out = self.bounds.canonical()
        if self.filters:
            out["filters"] = [[f.prop, f.op, f.json()] for f in self.filters]
        if self.cql2:
            out["filter"] = [list(x) for x in self.cql2]
        if self.sortby:
            out["sortby"] = [list(x) for x in self.sortby]
        if self.limit is not None:
            out["limit"] = self.limit
        extras: dict[str, list[object]] = {}
        for key, text in self.extra:
            extras.setdefault(key, []).append(json.loads(text))
        out.update(extras)
        if self.conflicts:
            out["conflicts"] = list(self.conflicts)
        return out

    def key(self) -> str:
        """Return the result-set key: the SHA-256 of the canonical JSON."""
        return hashlib.sha256(dumps(self.canonical()).encode()).hexdigest()

    def search_body(self) -> dict[str, object]:
        """Return the effective filter as a STAC item-search body, for display."""
        out = self.bounds.canonical()
        if self.limit is not None:
            out["limit"] = self.limit
        tree, text = self.cql2_json(), self.cql2_text()
        if tree is not None:
            out |= {"filter-lang": "cql2-json", "filter": tree}
        elif text is not None:
            out |= {"filter-lang": "cql2-text", "filter": text}
        if self.sortby:
            out["sortby"] = [{"field": p, "direction": d} for p, d in self.sortby]
        out.update((k, json.loads(v)) for k, v in self.extra)
        return out

    def cql2_text(self) -> str | None:
        """Render the filters and written CQL2 as one CQL2 text.

        ``None`` when there is nothing to render or a CQL2 JSON part is present.
        """
        if any(lang != "cql2-text" for lang, _ in self.cql2):
            return None
        parts = [f"({text})" for _, text in self.cql2]
        return " AND ".join(parts + [f.text() for f in self.filters]) or None

    def cql2_json(self) -> dict[str, object] | None:
        """Render the filters and written CQL2 as one CQL2 JSON.

        ``None`` unless every written part is CQL2 JSON and one is present.
        """
        if {lang for lang, _ in self.cql2} != {"cql2-json"}:
            return None
        args = [json.loads(text) for _, text in self.cql2]
        args += [f.tree() for f in self.filters]
        return args[0] if len(args) == 1 else {"op": "and", "args": args}
