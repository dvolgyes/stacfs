"""Fetch one STAC document and normalize it (§4.1)."""

from stacfs.backends.doc import Doc
from stacfs.net.fetcher import Fetcher
from stacfs.stac.normalize import normalize


def load(fetcher: Fetcher, url: str, *, payload: Doc | None = None) -> Doc:
    """Return the normalized STAC document at ``url``; POST ``payload`` when given."""
    return normalize(fetcher.json(url, payload=payload), url).doc
