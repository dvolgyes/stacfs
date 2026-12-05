"""The scheme and authority of a URL, to detect a change of site (§9.1)."""

from stacfs.net.split import split


def site(url: str) -> tuple[str, str]:
    """Return the scheme and network location of ``url``; empty if it does not parse."""
    parts = split(url)
    return (parts.scheme, parts.netloc) if parts else ("", "")
