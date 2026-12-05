"""A missing document as ``None`` (§14)."""

from collections.abc import Callable
from errno import ENOENT

from stacfs.backends.doc import Doc
from stacfs.errors import StacError


def absent(fetch: Callable[[str], Doc], url: str) -> Doc | None:
    """Return ``fetch(url)``, or ``None`` when the document does not exist.

    Args:
        fetch: Reads one document.
        url: The document URL.

    Returns:
        The document, or ``None`` after ENOENT.

    Raises:
        StacError: For every other failure.
    """
    try:
        return fetch(url)
    except StacError as err:
        if err.code == ENOENT:
            return None
        raise
