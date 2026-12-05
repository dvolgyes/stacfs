"""Resolution of one href against the location of its document (D26)."""

from pathlib import Path
from urllib.parse import urljoin, urlunsplit

from stacfs.net.split import split


def resolve(href: object, base: str | Path) -> str | None:
    """Return ``href`` as an absolute remote URL, or None for a local href.

    A local href is a ``file`` URL, a path, a Windows drive path, a URL
    without a host, or any relative href in a local document (``base`` is
    a ``Path``). A relative href in a remote document resolves against
    ``base``, also for object-store schemes that ``urljoin`` does not
    treat as hierarchical.

    Args:
        href: The href as found in the document.
        base: The URL the document was read from, or its local path.

    Returns:
        The absolute URL, or None if it is local or not text.
    """
    if not isinstance(href, str) or not href:
        return None
    given = split(href)
    if given is None:
        return None
    url = href if isinstance(base, Path) or given.scheme else _join(href, base)
    parts = split(url)
    remote = (
        parts is not None
        and len(parts.scheme) > 1
        and parts.scheme != "file"
        and bool(parts.netloc)
    )
    return url if remote else None


def _join(href: str, base: str) -> str:
    parts = split(base)
    if parts is None:
        return ""
    joined = split(urljoin(urlunsplit(("https", *parts[1:])), href))
    return urlunsplit((parts.scheme, *joined[1:])) if joined else ""
