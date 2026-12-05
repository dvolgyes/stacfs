"""The order of root-scope results over providers (§5.5)."""

import heapq
from collections.abc import Sequence
from functools import cmp_to_key, partial
from itertools import chain

from stacfs.backends.doc import Doc

type Hit = tuple[str, Doc]


def merge(
    parts: Sequence[Sequence[Hit]], sortby: tuple[tuple[str, str], ...]
) -> list[Hit]:
    """Concatenate the per-provider results, or merge them by ``sortby``.

    Each part is already in server order. A missing value sorts last; numbers
    sort before strings.

    Args:
        parts: The hits of each provider, in provider-name order.
        sortby: ``(field, direction)`` pairs; empty keeps provider order.

    Returns:
        All hits in result order.
    """
    if not sortby:
        return list(chain.from_iterable(parts))
    return list(heapq.merge(*parts, key=cmp_to_key(partial(_compare, sortby))))


def _compare(sortby: tuple[tuple[str, str], ...], a: Hit, b: Hit) -> int:
    for name, direction in sortby:
        x, y = _rank(a[1], name), _rank(b[1], name)
        if x != y:
            flip = direction == "desc" and x[0] == y[0] != 2
            return (1 if x < y else -1) if flip else (-1 if x < y else 1)
    return 0


def _rank(doc: Doc, name: str) -> tuple[int, float, str]:
    field = name.removeprefix("properties.")
    props = doc.get("properties")
    value = props.get(field) if isinstance(props, dict) else None
    if value is None:
        value = doc.get(field)
    if isinstance(value, bool) or value is None:
        return (2, 0.0, "") if value is None else (1, 0.0, str(value))
    if isinstance(value, int | float):
        return (0, float(value), "")
    return (1, 0.0, str(value))
