"""The error for an HTTP status (§12)."""

from errno import EACCES, EIO, ENOENT
from typing import NoReturn

from stacfs.errors import StacError
from stacfs.net.bare import bare


def fail(method: str, url: str, status: int) -> NoReturn:
    """Raise the error for a failed request; the URL loses its query.

    401 and 403 give ``EACCES``, 404 and 410 give ``ENOENT``, others ``EIO``.

    Args:
        method: The request method.
        url: The request URL.
        status: The reply status.

    Raises:
        StacError: Always.
    """
    code = {401: EACCES, 403: EACCES, 404: ENOENT, 410: ENOENT}.get(status, EIO)
    raise StacError(code, f"{method} {bare(url)}: HTTP {status}", status=status)
