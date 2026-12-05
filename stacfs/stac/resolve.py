"""Resolution of one href against the location of its document (D26)."""

from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit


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
    if isinstance(base, Path) or urlsplit(href).scheme:
        url = href
    else:
        parts = urlsplit(base)
        joined = urlsplit(urljoin(urlunsplit(("https", *parts[1:])), href))
        url = urlunsplit((parts.scheme, *joined[1:]))
    parts = urlsplit(url)
    remote = len(parts.scheme) > 1 and parts.scheme != "file" and bool(parts.netloc)
    return url if remote else None
