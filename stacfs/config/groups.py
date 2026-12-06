"""Groups of trusted asset rules in the config file (§8.1, §8.5)."""

from collections.abc import Callable, Mapping

from stacfs.invalid import Invalid

_GROUP = frozenset({"match", "rules"})
_MATCH = frozenset({"provider", "collection"})

type Parse[R] = Callable[[object, Mapping[str, str], str], R | Invalid]


def groups[T](value: object, section: str, parse: Parse[T]) -> tuple[T, ...] | Invalid:
    """Return the rules of a list of groups, in order.

    Each group has an optional ``match`` with ``provider`` and ``collection``
    globs, ``*`` when absent, and a ``rules`` list. ``parse`` checks each
    rule with the match of its group and its place. Refusals name the
    place, never a value.

    Args:
        value: The parsed list.
        section: The config key, for refusals.
        parse: Makes one rule, or says why not.

    Returns:
        The rules, or why one is refused.
    """
    if not isinstance(value, list):
        return Invalid(f"config: {section} must be a list")
    found: list[T] = []
    for index, group in enumerate(value):
        rules = _group(group, f"{section}[{index}]", parse)
        if isinstance(rules, Invalid):
            return rules
        found.extend(rules)
    return tuple(found)


def _group[T](group: object, where: str, parse: Parse[T]) -> list[T] | Invalid:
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
    found: list[T] = []
    for index, item in enumerate(group["rules"]):
        rule = parse(item, match, f"{where}.rules[{index}]")
        if isinstance(rule, Invalid):
            return rule
        found.append(rule)
    return found
