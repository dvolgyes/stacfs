"""The ``asset_names`` rules of the config file (§8.1)."""

import re
from collections.abc import Mapping

from stacfs.assets.fields import fields
from stacfs.assets.rule import Rule
from stacfs.config.groups import groups
from stacfs.invalid import Invalid


def asset_names(value: object) -> tuple[Rule, ...] | Invalid:
    """Return the rules of an ``asset_names`` list, in order.

    Each group has an optional ``match`` with ``provider`` and ``collection``
    globs, ``*`` when absent, and a ``rules`` list of ``key`` patterns and
    ``name`` templates. Patterns and template fields are checked here, so a
    mount never starts with a rule that cannot apply. Refusals name the
    place, never a value.

    Args:
        value: The parsed list.

    Returns:
        The rules, or why one is refused.
    """
    return groups(value, "asset_names", _rule)


def _rule(item: object, match: Mapping[str, str], where: str) -> Rule | Invalid:
    if not (
        isinstance(item, dict)
        and set(item) == {"key", "name"}
        and all(isinstance(v, str) for v in item.values())
    ):
        return Invalid(f"config: {where} needs exactly key and name, as text")
    try:
        key = re.compile(item["key"])
    except re.error:
        return Invalid(f"config: {where}.key is not a valid regular expression")
    if isinstance(fields(item["name"]), Invalid):
        return Invalid(f"config: {where}.name: every field must be a plain name")
    return Rule(
        key,
        item["name"],
        provider=match.get("provider", "*"),
        collection=match.get("collection", "*"),
    )
