"""The file name of one asset (§8.1)."""

from collections.abc import Mapping, Sequence
from fnmatch import fnmatchcase

from stacfs.assets.fields import fields
from stacfs.assets.mime import extension
from stacfs.assets.rule import Rule
from stacfs.names.encode import encode

KEY_LIMIT = 1024


def named(
    key: str,
    asset: Mapping[str, object],
    rules: Sequence[Rule],
    where: tuple[str, str],
) -> str:
    """Return the encoded name of the asset's data file in the item directory.

    The first rule whose globs match ``where`` and whose ``key`` fully matches
    gives the name, when every field of its template has a value. Otherwise
    the name is ``{key}.{ext}``, or ``key`` when it already ends in ``.{ext}``.

    Args:
        key: The asset key.
        asset: The asset object.
        rules: The trusted rules, in order.
        where: The encoded provider and collection names.

    Returns:
        The file name.
    """
    ext = extension(asset.get("href"), asset.get("type"))
    if len(key) <= KEY_LIMIT:
        for rule in rules:
            name = _applied(rule, key, ext, asset, where)
            if name:
                return encode(name)
    if key.lower().endswith(f".{ext.lower()}"):
        return encode(key)
    return encode(f"{key}.{ext}")


def _applied(
    rule: Rule, key: str, ext: str, asset: Mapping[str, object], where: tuple[str, str]
) -> str | None:
    if not (
        fnmatchcase(where[0], rule.provider) and fnmatchcase(where[1], rule.collection)
    ):
        return None
    match = rule.key.fullmatch(key)
    needed = fields(rule.name)
    if match is None or not isinstance(needed, frozenset):
        return None
    values = {n: v for n, v in match.groupdict().items() if v is not None}
    values |= {"key": key, "ext": ext}
    common = _common(asset)
    if common:
        values["common_name"] = common
    if not needed <= values.keys():
        return None
    return rule.name.format_map(values)


def _common(asset: Mapping[str, object]) -> str | None:
    for field, name in (("eo:bands", "common_name"), ("bands", "eo:common_name")):
        bands = asset.get(field)
        if (
            isinstance(bands, list)
            and len(bands) == 1
            and isinstance(bands[0], Mapping)
        ):
            value = bands[0].get(name)
            if isinstance(value, str) and value:
                return value
    return None
