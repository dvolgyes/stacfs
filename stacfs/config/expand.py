"""``${NAME}`` substitution in config values (§9.5)."""

import re
from collections.abc import Iterable, Mapping

from stacfs.invalid import Invalid

_VAR = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


def expand(value: object, env: Mapping[str, str]) -> object:
    """Replace each ``${NAME}`` in the strings of ``value`` by ``env[NAME]``.

    Mappings and lists are walked; keys are not changed. A name that
    ``env`` lacks makes the result an ``Invalid`` that names the variable,
    never a value.

    Args:
        value: A parsed YAML value.
        env: The environment.

    Returns:
        The value with substitutions, or ``Invalid``.
    """
    if isinstance(value, str):
        return _text(value, env)
    if isinstance(value, Mapping):
        pairs = [(key, expand(item, env)) for key, item in value.items()]
        return _first(item for _, item in pairs) or dict(pairs)
    if isinstance(value, list):
        items = [expand(item, env) for item in value]
        return _first(items) or items
    return value


def _text(value: str, env: Mapping[str, str]) -> str | Invalid:
    missing = [name for name in _VAR.findall(value) if name not in env]
    if missing:
        return Invalid(f"config: environment variable {missing[0]} is not set")
    return _VAR.sub(lambda m: env[m.group(1)], value)


def _first(items: Iterable[object]) -> Invalid | None:
    return next((item for item in items if isinstance(item, Invalid)), None)
