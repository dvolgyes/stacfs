"""Query segments of a path: ``?q=[NAME:]EXPR`` and ``?search=…`` (§6.1)."""

import re
from dataclasses import dataclass
from typing import Self

from stacfs.invalid import Invalid
from stacfs.query.model import Query
from stacfs.query.pathform import expression

PREFIXES = ("?q=", "?search=")
_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")


@dataclass(frozen=True)
class Segment:
    """A parsed query segment.

    :ivar text: The segment as written in the path.
    :ivar name: The query name, or ``None``.
    :ivar query: The filter; ``None`` for the written form, which ``filter.json``
        defines.
    """

    text: str
    name: str | None
    query: Query | None

    @staticmethod
    def match(text: str) -> bool:
        """Return whether a path segment is a query segment."""
        return text.startswith(PREFIXES)

    @classmethod
    def written(cls, text: str) -> bool:
        """Return whether a path segment is a written-form query segment."""
        if not cls.match(text):
            return False
        segment = cls.parse(text)
        return isinstance(segment, Segment) and segment.query is None

    @classmethod
    def parse(cls, text: str) -> Self | Invalid:
        """Parse a query segment.

        A bare name is the written form. Text before the first ``:`` is the
        name when it is a valid name; a leading ``:`` gives no name.
        """
        rest = text.split("=", 1)[1]
        if _NAME.fullmatch(rest):
            return cls(text, rest, None)
        head, sep, tail = rest.partition(":")
        named = bool(sep) and (not head or _NAME.fullmatch(head) is not None)
        name, expr = (head or None, tail) if named else (None, rest)
        if not expr:
            return Invalid(f"query segment {text!r} has no constraint")
        query = expression(expr)
        return query if isinstance(query, Invalid) else cls(text, name, query)
