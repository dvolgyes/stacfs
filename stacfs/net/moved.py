"""The target of a redirect (§9.1)."""

from urllib.parse import urljoin

from stacfs.net.split import split


def moved(url: str, location: str) -> str:
    """Return ``location`` resolved against ``url``.

    A ``location`` that does not parse is returned unchanged, so the next
    request refuses it.
    """
    return urljoin(url, location) if split(location) is not None else location
