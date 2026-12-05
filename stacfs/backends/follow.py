"""The ``next`` link of a normalized STAC response, as a cursor (§5.1, D20)."""

import json

from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.origin import origin
from stacfs.compact import dumps
from stacfs.net.bare import bare

_METHODS = frozenset({"GET", "POST"})


def follow(doc: Doc, api: str, sent: str | None) -> Cursor | str | None:
    """Return the cursor of the first usable ``next`` link of ``doc``.

    Links are already absolute (§9.3). The link is used exactly as given:
    ``href``, ``method``, ``body``, and ``merge``.

    Args:
        doc: The normalized response.
        api: The API URL; a link to another origin is not followed.
        sent: The canonical JSON body of the request, for ``merge``.

    Returns:
        The cursor; a reason when the link is not followed; ``None`` without one.
    """
    links = doc.get("links")
    for link in links if isinstance(links, list) else []:
        if not isinstance(link, dict) or link.get("rel") != "next":
            continue
        href = link.get("href")
        method = str(link.get("method", "GET")).upper()
        if not isinstance(href, str) or method not in _METHODS:
            return "a next link that is not usable"
        if origin(href) != origin(api):
            return f"a next link to another origin is not followed: {bare(href)}"
        return Cursor(href, method, _body(link, method, sent))
    return None


def _body(link: dict[object, object], method: str, sent: str | None) -> str | None:
    if method == "GET":
        return None
    given = link.get("body")
    base = json.loads(sent) if sent is not None else {}
    if not isinstance(given, dict):
        return sent
    return dumps(base | given if link.get("merge") is True else given)
