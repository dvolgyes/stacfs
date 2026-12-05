"""Bounding boxes of a query (§6.2): validation, AND, and canonical JSON."""

import math
import operator
from dataclasses import dataclass
from typing import Self

from stacfs.invalid import Invalid


@dataclass(frozen=True)
class Box:
    """A box ``(w, s, e, n)`` or ``(w, s, low, e, n, high)``.

    A box never crosses the antimeridian.

    :ivar values: The 4 or 6 coordinates.
    """

    values: tuple[float, ...]

    @classmethod
    def parse(cls, value: object) -> Self | Invalid:
        """Validate 4 or 6 finite numbers with west <= east and south <= north."""
        items = value if isinstance(value, list) else []
        numbers = [
            float(v)
            for v in items
            if isinstance(v, float)
            or (isinstance(v, int) and not isinstance(v, bool) and abs(v) < 2**53)
        ]
        if len(numbers) not in {4, 6} or len(numbers) != len(items):
            return Invalid("needs 4 or 6 numbers")
        half = len(numbers) // 2
        w, s, e, n = numbers[0], numbers[1], numbers[half], numbers[half + 1]
        if not all(map(math.isfinite, numbers)):
            return Invalid("needs finite numbers")
        if not (-180 <= w <= e <= 180 and -90 <= s <= n <= 90):
            return Invalid("needs west <= east in -180..180, south <= north in -90..90")
        if half == 3 and numbers[2] > numbers[5]:
            return Invalid("minimum height above maximum height")
        return cls(tuple(numbers))

    @property
    def empty(self) -> bool:
        """Whether the box is the empty result of an AND."""
        half = len(self.values) // 2
        return any(map(operator.gt, self.values[:half], self.values[half:]))

    def __and__(self, other: Self) -> Self:
        """Return the intersection; a 3D box meets a 2D box in 2D."""
        a, b = self.values, other.values
        if len(a) != len(b):
            a, b = _flat(a), _flat(b)
        half = len(a) // 2
        low = map(max, a[:half], b[:half])
        high = map(min, a[half:], b[half:])
        return type(self)((*low, *high))

    def as_json(self) -> list[float | int]:
        """Return the coordinates, with integral values as ``int``."""
        return [int(v) if v.is_integer() else v for v in self.values]


def _flat(values: tuple[float, ...]) -> tuple[float, ...]:
    if len(values) == 4:
        return values
    return values[0], values[1], values[3], values[4]
