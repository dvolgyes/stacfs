"""Which assets an item directory shows, and under which names (§8.1, D36)."""

from collections.abc import Mapping, Sequence

from stacfs.assets.named import named
from stacfs.assets.ondemand import ondemand
from stacfs.assets.rule import Rule
from stacfs.assets.table import Table


def tabulate(
    assets: object,
    rules: Sequence[Rule],
    where: tuple[str, str],
    *,
    zips: bool,
    packed: str | None = None,
) -> Table:
    """Return the shown assets of an item and their data file names.

    Args:
        assets: The item's ``assets`` member.
        rules: The trusted rename rules, in order.
        where: The encoded provider and collection names.
        zips: Whether on-demand zips are shown (``--cdse-zip``).
        packed: The asset key shown as a directory of that name instead of
            a data file; its asset stays under ``assets/`` (§8.7).

    Returns:
        The asset keys, data file names, and name clashes.
    """
    shown = _shown(assets, where[0], zips=zips)
    owners: dict[str, list[str]] = {}
    for key, asset in shown.items():
        owners.setdefault(named(key, asset, rules, where), []).append(key)
    folders = () if packed is None else (packed,)
    return Table(
        tuple(shown),
        {
            name: keys[0]
            for name, keys in owners.items()
            if len(keys) == 1 and packed not in {name, keys[0]}
        },
        tuple(
            f"assets {', '.join(keys)} share the name {name}; none is listed under it"
            for name, keys in owners.items()
            if len(keys) > 1
        ),
        folders,
    )


def _shown(
    assets: object, provider: str, *, zips: bool
) -> dict[str, Mapping[str, object]]:
    if not isinstance(assets, Mapping):
        return {}
    found = {str(k): a for k, a in assets.items() if isinstance(a, Mapping) and str(k)}
    if zips:
        return found
    return {k: a for k, a in found.items() if not ondemand(provider, a.get("href"))}
