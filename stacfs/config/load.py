"""The config file: YAML with ``${NAME}`` substitution (§3.1, §9.2, §9.5)."""

from collections.abc import Mapping

from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError

from stacfs.config.assets import assets
from stacfs.config.credentials import credentials
from stacfs.config.expand import expand
from stacfs.config.mapped import Mapped
from stacfs.config.model import Config
from stacfs.config.settings import KEYS, settings
from stacfs.invalid import Invalid

_SECTIONS = frozenset({"credentials", "providers", "asset_names", "asset_bands"})
_REMOVED = "allow_private_hosts"


def load(text: str, env: Mapping[str, str]) -> Config | Invalid:
    """Parse a config document.

    Unknown top-level keys are refused, so a misspelled limit is not
    silently ignored. Refusals never quote a value.

    Args:
        text: The YAML text.
        env: The environment for ``${NAME}`` substitution.

    Returns:
        The configuration, or why it is refused.
    """
    try:
        raw = YAML(typ="safe", pure=True).load(text)
    except YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark is not None else ""
        return Invalid(f"config: not valid YAML{where}")
    doc = expand({} if raw is None else raw, env)
    if isinstance(doc, Invalid):
        return doc
    if not isinstance(doc, dict):
        return Invalid("config: the top level must be a mapping")
    if _REMOVED in doc:
        return Invalid(
            f"config: {_REMOVED} was removed; a provider reaches private and "
            "loopback addresses when its root does (§9.3)"
        )
    unknown = sorted(
        str(key) for key in doc if key not in KEYS and key not in _SECTIONS
    )
    if unknown:
        return Invalid(f"config: unknown key {unknown[0]!r}")
    return _build(doc)


def _build(doc: dict[str, object]) -> Config | Invalid:
    found = settings(doc)
    entries = credentials(doc.get("credentials", []))
    mapped = _providers(doc.get("providers", []))
    rules = assets(doc)
    if isinstance(found, Invalid):
        return found
    if isinstance(entries, Invalid):
        return entries
    if isinstance(mapped, Invalid):
        return mapped
    if isinstance(rules, Invalid):
        return rules
    return Config(found[0], found[1], entries, mapped, *rules)


def _providers(value: object) -> tuple[Mapped, ...] | Invalid:
    if not isinstance(value, list):
        return Invalid("config: providers must be a list")
    found: list[Mapped] = []
    for index, item in enumerate(value):
        if not isinstance(item, dict) or set(item) != {"name", "target"}:
            return Invalid(f"config: providers[{index}] needs exactly name and target")
        name, target = item["name"], item["target"]
        if not isinstance(name, str) or not isinstance(target, str):
            return Invalid(f"config: providers[{index}]: name and target must be text")
        mapped = Mapped.parse(name, target)
        if isinstance(mapped, Invalid):
            return mapped
        found.append(mapped)
    return tuple(found)
