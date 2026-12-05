"""What a STAC API offers, from its conformance classes (§14)."""

import re
from dataclasses import dataclass
from typing import Self

_STAC = re.compile(
    r"https://api\.stacspec\.org/v1\.[^/#]+/(?P<part>[a-z-]+)(?:#(?P<frag>[a-z-]+))?"
)
_FEATURES = "http://www.opengis.net/spec/ogcapi-features-1/1.0/conf/core"


@dataclass(frozen=True)
class Capabilities:
    """The features of a STAC API that stacfs uses.

    :ivar core: STAC API Core; selects the API backend for a mapped provider.
    :ivar search: Item search (``/search``).
    :ivar filter: The CQL2 ``filter`` extension of item search, with ``/queryables``.
    :ivar query: The ``query`` extension of item search.
    :ivar sort: The ``sort`` extension of item search.
    :ivar fields: The ``fields`` extension of item search.
    :ivar items: The ``/collections/{coll}/items`` endpoint.
    """

    core: bool = False
    search: bool = False
    filter: bool = False
    query: bool = False
    sort: bool = False
    fields: bool = False
    items: bool = False

    @classmethod
    def parse(cls, conforms: object) -> Self:
        """Read the capabilities from a ``conformsTo`` value.

        Args:
            conforms: The ``conformsTo`` member of a landing page; anything
                that is not a list of strings counts as empty.

        Returns:
            The capabilities; a static catalog has none.
        """
        texts = (
            [c for c in conforms if isinstance(c, str)]
            if isinstance(conforms, list)
            else []
        )
        found = {(m["part"], m["frag"]) for c in texts if (m := _STAC.fullmatch(c))}
        names = {frag for part, frag in found if part == "item-search"}
        return cls(
            core=("core", None) in found,
            search=None in names,
            filter="filter" in names,
            query="query" in names,
            sort="sort" in names,
            fields="fields" in names,
            items=("ogcapi-features", None) in found or _FEATURES in texts,
        )
