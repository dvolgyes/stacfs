"""The category of each provider, from its root, decided once at mount (§9.3)."""

from collections.abc import Callable, Iterable
from dataclasses import replace

from stacfs.invalid import Invalid
from stacfs.net.rooted import rooted
from stacfs.providers.spec import Spec


def categorized(
    specs: Iterable[Spec], resolve: Callable[[str], list[str]]
) -> tuple[Spec, ...] | Invalid:
    """Return the providers with the category of their roots.

    The root host names are resolved here, once. A provider whose root
    cannot be used refuses the whole mount.

    Args:
        specs: The providers.
        resolve: Gives the addresses of a host name.

    Returns:
        The providers, or why a root is refused, naming the provider.
    """
    found: list[Spec] = []
    for spec in specs:
        reach = rooted(spec.target, resolve)
        if isinstance(reach, Invalid):
            return Invalid(f"provider {spec.name}: {reach.reason}")
        found.append(replace(spec, reach=reach))
    return tuple(found)
