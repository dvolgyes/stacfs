"""Parsing of URLs from untrusted text (D26, §9.3)."""

from urllib.parse import SplitResult, urlsplit


def split(url: str) -> SplitResult | None:
    """Return the parts of ``url``, or ``None`` if it does not parse.

    ``urlsplit`` refuses some text, such as an unclosed ``[`` or a host that
    changes under NFKC normalization, and ``port`` refuses a port out of range;
    both refusals become ``None`` here.
    """
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError:
        return None
    return parts
