"""The file names of the items of a page (§4.2, §5.6)."""

from stacfs.backends.page import Page
from stacfs.names.registry import Names


def itemnames(names: Names, page: Page) -> list[str]:
    """Return the encoded IDs of the items of ``page``, in server order."""
    return [
        names.name(i) for doc in page.items if isinstance(i := doc.get("id"), str) and i
    ]
