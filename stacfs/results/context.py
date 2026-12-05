"""``context.json`` of a query directory (§5.2, §5.3)."""

import json

from stacfs.results.outcome import Outcome


def context(outcome: Outcome) -> bytes:
    """Return the matched count, its kind, the returned items, the limit, and truncation.

    Args:
        outcome: The snapshots; an ``error`` state raises its failure.

    Returns:
        The file content.
    """
    returned = len(outcome.hits())
    matched, kind = outcome.matched()
    doc = {
        "matched": matched,
        "matched_kind": kind,
        "returned": returned,
        "limit": outcome.query.limit,
        "truncated": outcome.truncated(),
    }
    return (json.dumps(doc, indent=2) + "\n").encode()
