"""The breadth-first walk over the child links of a static catalog (§3.1, §14)."""

from collections import deque
from collections.abc import Callable

from stacfs.backends.doc import Doc
from stacfs.backends.tree import Tree
from stacfs.errors import StacError


def walk(root: Doc, url: str | None, load: Callable[[str], Doc], limit: int) -> Tree:
    """Find every collection reachable through child links, at any depth.

    A collection owns its item links and those of its descendant catalogs.
    When two collections have the same ID, the first in breadth-first order
    wins. A child that fails to load is noted and skipped.

    Args:
        root: The normalized root document.
        url: The root URL; ``None`` for a local root.
        load: Returns the normalized document at a URL.
        limit: Most child documents loaded.

    Returns:
        The collections and their item URLs.
    """
    tree = Tree()
    queue: deque[tuple[Doc, str | None, str | None]] = deque([(root, url, None)])
    seen = {url}
    while queue:
        doc, where, owner = queue.popleft()
        owner = _enter(tree, doc, where, owner)
        for rel, href in _links(doc):
            if rel == "item" and owner is not None:
                tree.items[owner].append(href)
            if rel != "child" or href in seen:
                continue
            if len(seen) > limit:
                full = f"more than {limit} catalogs; the rest is not walked"
                tree.notes.extend(() if full in tree.notes else (full,))
                continue
            seen.add(href)
            try:
                queue.append((load(href), href, owner))
            except StacError as err:
                tree.notes.append(err.message)
    return tree


def _enter(tree: Tree, doc: Doc, where: str | None, owner: str | None) -> str | None:
    cid = doc.get("id")
    if doc.get("type") != "Collection" or not isinstance(cid, str):
        return owner
    if cid in tree.collections:
        tree.notes.append(f"collection {cid} found twice; the first is used")
        return None
    tree.collections[cid] = doc
    tree.urls[cid] = where
    tree.items[cid] = []
    return cid


def _links(doc: Doc) -> list[tuple[str, str]]:
    links = doc.get("links")
    return [
        (rel, href)
        for link in (links if isinstance(links, list) else [])
        if isinstance(link, dict)
        and isinstance(rel := link.get("rel"), str)
        and isinstance(href := link.get("href"), str)
    ]
