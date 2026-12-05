"""Request URLs of a product tree (§8.7)."""

from collections.abc import Sequence

ORIGIN = "https://download.dataspace.copernicus.eu/odata/v1"


def url(uuid: str, names: Sequence[str], last: str) -> str:
    """Return ``…/Products({uuid})/Nodes(n1)/…/Nodes(nk)/{last}``.

    ``uuid`` and ``names`` must be checked already: a lowercase UUID and
    plain names, which need no escaping in the path.
    """
    nodes = "".join(f"/Nodes({n})" for n in names)
    return f"{ORIGIN}/Products({uuid}){nodes}/{last}"
