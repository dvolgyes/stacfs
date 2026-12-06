"""The search of a result set, with only the fields that its pages use (§5.4)."""

from dataclasses import replace

from stacfs.backends.cursor import Cursor
from stacfs.backends.page import Page
from stacfs.backends.protocol import Backend
from stacfs.compact import dumps
from stacfs.invalid import Invalid
from stacfs.query.model import Query
from stacfs.results.slimmed import slimmed

_FIXED = ("id", "collection", "properties.datetime")
_DROPPED = ("geometry", "bbox", "links")


def slim(
    backend: Backend, columns: tuple[str, ...], query: Query, cursor: Cursor | None
) -> Page | Invalid:
    """Return one result page, with fewer fields where the source allows it.

    Pages carry the item ID, collection, ``datetime``, the ``results.tsv``
    columns, and the ``sortby`` keys; ``assets`` only with the ``gsd``
    column, whose fallback reads asset ``gsd``. The items of such a page do
    not fill the item cache, and ``results.geojson`` reads them in full.

    Args:
        backend: The source.
        columns: The ``results.tsv`` columns.
        query: The effective filter.
        cursor: The page, or ``None`` for the first one.

    Returns:
        The page, or why the source cannot evaluate ``query``.
    """
    if not slimmed(backend.capabilities(), query):
        return backend.search(query, cursor)
    props = [f"properties.{c}" for c in columns]
    if "proj:code" in columns:
        props.append("properties.proj:epsg")
    if "gsd" in columns:
        props.append("assets")
    for name, _ in query.sortby:
        bare = name.removeprefix("properties.")
        props.extend((f"properties.{bare}", bare))
    include = list(dict.fromkeys((*_FIXED, *props)))
    exclude = [*_DROPPED, *(() if "assets" in include else ("assets",))]
    spec = {"include": include, "exclude": exclude}
    fielded = replace(query, extra=(*query.extra, ("fields", dumps(spec))))
    return backend.search(fielded, cursor)
