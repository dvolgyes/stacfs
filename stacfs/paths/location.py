"""The parsed form of a mount path (§4.1)."""

from dataclasses import dataclass
from typing import Literal

from stacfs.query.segment import Segment

type Kind = Literal["object", "query", "view", "link"]


@dataclass(frozen=True)
class Location:
    """A parsed mount path.

    - ``object``: a canonical path without query segments.
    - ``query``: a query directory at scope ``parts``, or the entry ``rest`` in it.
    - ``view``: a filtered provider or collection ``parts``, or ``rest`` in it.
    - ``link``: the item ``parts`` below a query segment; a symlink.

    :ivar kind: What the path names.
    :ivar parts: The object segments (encoded names) that the path names.
    :ivar chain: The query segments on the path, outermost first.
    :ivar rest: The names after the scope that are not object segments: a result
        file, ``@next``, or ``@page/…``.
    :ivar raw: Every segment of the path.
    """

    kind: Kind
    parts: tuple[str, ...]
    chain: tuple[Segment, ...] = ()
    rest: tuple[str, ...] = ()
    raw: tuple[str, ...] = ()

    @property
    def container(self) -> tuple[str, ...]:
        """The segments of the directory that holds the last query segment."""
        last = max(i for i, s in enumerate(self.raw) if Segment.match(s))
        return self.raw[:last]

    @property
    def last(self) -> Segment:
        """The innermost query segment."""
        return self.chain[-1]
