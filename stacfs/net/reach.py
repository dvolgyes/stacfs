"""Provider categories, and the address categories each may reach (§9.3).

``Reach`` names the category of an address, and of a provider by its root:
``PUBLIC`` < ``PRIVATE`` < ``LOOPBACK``. A provider reaches the addresses of
its own category and of every lower one: a loopback root may link to private
and public addresses, a private root to public ones, and a public root only
to public ones.
"""

from enum import IntEnum

Reach = IntEnum("Reach", [("PUBLIC", 0), ("PRIVATE", 1), ("LOOPBACK", 2)])


def reachable(reach: Reach, scheme: str) -> frozenset[Reach]:
    """Return the address categories that a provider of ``reach`` may connect to.

    HTTPS reaches every category up to ``reach``. Plain HTTP reaches only
    the private and loopback categories up to ``reach``, so a public address
    is never read without TLS. Any other scheme reaches nothing.

    Args:
        reach: The category of the provider.
        scheme: The URL scheme of the request.

    Returns:
        The allowed categories.
    """
    lowest = {"https": Reach.PUBLIC, "http": Reach.PRIVATE}.get(scheme)
    if lowest is None:
        return frozenset()
    return frozenset(r for r in Reach if lowest <= r <= reach)
