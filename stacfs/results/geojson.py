"""``results.geojson`` of a query directory (§5.2, §8.6)."""

import json

from stacfs.project.redacted import redacted
from stacfs.results.outcome import Outcome


def geojson(outcome: Outcome) -> bytes:
    """Return the items of the result files as a FeatureCollection, hrefs redacted.

    Args:
        outcome: The snapshots; an ``error`` state raises its failure.

    Returns:
        The file content.
    """
    features = [redacted(doc) for _, doc in outcome.hits()]
    doc = {"type": "FeatureCollection", "features": features}
    return (json.dumps(doc, indent=2) + "\n").encode()
