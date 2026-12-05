"""The entries of an OData ``Nodes`` listing (§8.7)."""

import re
from collections.abc import Mapping

from stacfs.invalid import Invalid
from stacfs.products.entry import Entry
from stacfs.products.listing import Listing

PLAIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,254}")


def parse(doc: Mapping[str, object]) -> Listing | Invalid:
    """Return the entries of ``result`` with a plain name and a count.

    An entry with ``ChildrenNumber`` above 0 is a directory; another entry
    is a file of ``ContentLength`` bytes. Entries with another name or
    without such counts are left out and counted, so that a node name never
    needs encoding in a file name or in a request URL.
    """
    rows = doc.get("result")
    if not isinstance(rows, list):
        return Invalid("a Nodes listing without a result list")
    found = tuple(e for e in (_entry(r) for r in rows) if e is not None)
    return Listing(found, len(rows) - len(found))


def _entry(row: object) -> Entry | None:
    if not isinstance(row, Mapping):
        return None
    name, size, children = (
        row.get(k) for k in ("Name", "ContentLength", "ChildrenNumber")
    )
    counts = all(
        isinstance(n, int) and not isinstance(n, bool) and n >= 0
        for n in (size, children)
    )
    if not (counts and isinstance(name, str) and PLAIN.fullmatch(name)):
        return None
    folder = isinstance(children, int) and children > 0
    return Entry(name, folder, 0 if folder or not isinstance(size, int) else size)
