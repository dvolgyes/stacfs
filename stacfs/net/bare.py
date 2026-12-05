"""URLs for error messages (§9.5)."""

from urllib.parse import urlunsplit

from stacfs.net.split import split


def bare(url: str) -> str:
    """Return ``url`` without user info, query, and fragment, for error messages.

    Text that is no URL becomes ``(invalid URL)``.
    """
    parts = split(url)
    if parts is None:
        return "(invalid URL)"
    return urlunsplit(
        (parts.scheme, parts.netloc.rpartition("@")[2], parts.path, "", "")
    )
