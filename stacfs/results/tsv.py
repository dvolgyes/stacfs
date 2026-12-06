"""``results.tsv`` of a query directory (§5.2)."""

import json

from stacfs.clean import clean
from stacfs.results.outcome import Outcome
from stacfs.results.stated import stated

COLUMNS = ("eo:cloud_cover", "platform", "gsd", "proj:code")


def tsv(outcome: Outcome) -> bytes:
    """Return a header and one row per item, in result order.

    Args:
        outcome: The snapshots; an ``error`` state raises its failure.

    Returns:
        The file content.
    """
    rows = [["rank", "provider", "collection", "id", "datetime", *COLUMNS]]
    for rank, (provider, doc) in enumerate(outcome.hits(), start=1):
        props = doc.get("properties")
        found = props if isinstance(props, dict) else {}
        rows.append(
            [
                str(rank),
                provider,
                _cell(doc.get("collection")),
                _cell(doc.get("id")),
                _cell(found.get("datetime")),
                *(_cell(stated(doc, found, key)) for key in COLUMNS),
            ]
        )
    return "".join("\t".join(row) + "\n" for row in rows).encode()


def _cell(value: object) -> str:
    if value is None:
        return ""
    text = value if isinstance(value, str) else json.dumps(value)
    return clean(text).replace("\t", " ")
