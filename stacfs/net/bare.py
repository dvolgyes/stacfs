"""URLs for error messages (§9.5)."""

from urllib.parse import urlsplit, urlunsplit


def bare(url: str) -> str:
    """Return ``url`` without user info, query, and fragment, for error messages."""
    parts = urlsplit(url)
    return urlunsplit(
        (parts.scheme, parts.netloc.rpartition("@")[2], parts.path, "", "")
    )
