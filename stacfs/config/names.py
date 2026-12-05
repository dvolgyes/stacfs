"""The ``asset_names`` rules of the config file (§8.1)."""

import re

from stacfs.assets.fields import fields
from stacfs.assets.rule import Rule
from stacfs.invalid import Invalid

_GROUP = frozenset({"match", "rules"})
_MATCH = frozenset({"provider", "collection"})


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
    if not isinstance(value, list):
        return Invalid("config: asset_names must be a list")
    found: list[Rule] = []
    for index, group in enumerate(value):
        rules = _group(group, f"asset_names[{index}]")
        if isinstance(rules, Invalid):
            return rules
        found.extend(rules)
    return tuple(found)


def _group(group: object, where: str) -> list[Rule] | Invalid:
    if not isinstance(group, dict) or "rules" not in group or not set(group) <= _GROUP:
        return Invalid(f"config: {where} must be a mapping of match and rules")
    match = group.get("match", {})
    if not (
        isinstance(match, dict)
        and set(match) <= _MATCH
        and all(isinstance(v, str) for v in match.values())
    ):
        return Invalid(
            f"config: {where}.match must map provider and collection to globs"
        )
    if not isinstance(group["rules"], list):
        return Invalid(f"config: {where}.rules must be a list")
    found: list[Rule] = []
    for index, item in enumerate(group["rules"]):
        rule = _rule(item, match, f"{where}.rules[{index}]")
        if isinstance(rule, Invalid):
            return rule
        found.append(rule)
    return found


def _rule(item: object, match: dict[str, str], where: str) -> Rule | Invalid:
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
