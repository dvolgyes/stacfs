"""Datetime intervals of a query (§6.2): parsing, AND, and STAC text."""

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Self

from stacfs.invalid import Invalid
from stacfs.stamp import stamp

_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


@dataclass(frozen=True)
class Span:
    """A closed interval in UTC.

    :ivar start: The first instant, or ``None`` for an open start.
    :ivar end: The last instant, or ``None`` for an open end.
    """

    start: datetime | None
    end: datetime | None

    @classmethod
    def parse(cls, value: object) -> Self | Invalid:
        """Parse a STAC ``datetime``: an instant, a date, or an interval ``a/b``.

        An open end is empty or ``..``. A date covers its whole day; a time
        without an offset is UTC.
        """
        if not isinstance(value, str):
            return Invalid("must be a string")
        a, sep, b = value.partition("/")
        start, end = _instant(a, end=False), _instant(b if sep else a, end=True)
        if isinstance(start, Invalid):
            return start
        if isinstance(end, Invalid):
            return end
        if start is None is end:
            return Invalid("needs a start or an end")
        if start is not None and end is not None and start > end:
            return Invalid("ends before it starts")
        return cls(start, end)

    @property
    def empty(self) -> bool:
        """Whether the interval is the empty result of an AND."""
        return self.start is not None and self.end is not None and self.start > self.end

    def __and__(self, other: Self) -> Self:
        """Return the intersection."""
        starts = [x for x in (self.start, other.start) if x is not None]
        ends = [x for x in (self.end, other.end) if x is not None]
        return type(self)(max(starts, default=None), min(ends, default=None))

    def text(self) -> str:
        """Return the STAC ``datetime`` text: an instant, or ``a/b`` with ``..``."""
        if self.start is not None and self.start == self.end:
            return stamp(self.start)
        start = ".." if self.start is None else stamp(self.start)
        end = ".." if self.end is None else stamp(self.end)
        return f"{start}/{end}"


def _instant(text: str, *, end: bool) -> datetime | Invalid | None:
    if text in {"", ".."}:
        return None
    try:
        if _DATE.fullmatch(text):
            day = date.fromisoformat(text)
            return datetime.combine(day, time.max if end else time.min, UTC)
        value = datetime.fromisoformat(text)
    except ValueError:
        return Invalid(f"{text!r} is not RFC 3339")
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)
