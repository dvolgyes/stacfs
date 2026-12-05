"""URLs for display: no user info, no query values (§8.6)."""

from urllib.parse import urlunsplit

from stacfs.net.split import split


def redact(url: str) -> str:
    """Return ``url`` with user info and fragment removed and each query value ``REDACTED``.

    Query parameter names stay, so the agent sees which parameters exist.
    Text that is no URL becomes ``(invalid URL)``.
    """
    parts = split(url)
    if parts is None:
        return "(invalid URL)"
    names = (p.partition("=") for p in parts.query.split("&") if p)
    query = "&".join(f"{name}=REDACTED" if sep else name for name, sep, _ in names)
    netloc = parts.netloc.rpartition("@")[2]
    return urlunsplit((parts.scheme, netloc, parts.path, query, ""))
