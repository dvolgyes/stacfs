"""Whether an item shows the unpacked ``Product/`` tree (§8.7, D32)."""

from collections.abc import Mapping

from stacfs.assets.product_id import product_id
from stacfs.backends.doc import Doc
from stacfs.nodes.product import NAME
from stacfs.nodes.source import Source


def unpacked(source: Source, doc: Doc) -> str | None:
    """Return the product UUID when ``doc`` shows ``Product/``, else ``None``.

    The provider must have a tree, and the ``Product`` href must be an
    on-demand zip href (D36); the decision costs no request.
    """
    assets = doc.get("assets")
    found = assets.get(NAME) if isinstance(assets, Mapping) else None
    href = found.get("href") if isinstance(found, Mapping) else None
    return (
        product_id(source.spec.name, href) if source.packed.tree is not None else None
    )
