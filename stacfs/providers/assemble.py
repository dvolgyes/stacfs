"""The enabled providers of a mount, with their names checked (§3.1)."""

from collections.abc import Iterable, Sequence
from pathlib import Path

from stacfs.config.mapped import Mapped
from stacfs.invalid import Invalid
from stacfs.providers.builtins import BUILTINS
from stacfs.providers.spec import Spec
from stacfs.providers.target import target


def assemble(
    disabled: Iterable[str], mapped: Sequence[Mapped], cwd: Path
) -> tuple[Spec, ...] | Invalid:
    """Return the enabled providers, built-in first, in name order.

    Args:
        disabled: Flags of disabled built-in providers, such as ``mpc``.
        mapped: Providers from ``--map`` and the config file, in that order.
        cwd: The working directory, for relative local targets.

    Returns:
        The providers, or why the set is refused: an unknown flag, a refused
        target, or two providers with one name.
    """
    off = set(disabled)
    unknown = sorted(off - BUILTINS.keys())
    if unknown:
        return Invalid(f"unknown built-in provider {unknown[0]}")
    found = [spec for flag, spec in BUILTINS.items() if flag not in off]
    for entry in mapped:
        root = target(entry.target, cwd)
        if isinstance(root, Invalid):
            return Invalid(f"provider {entry.name}: {root.reason}")
        found.append(Spec(entry.name, root))
    names = [spec.name for spec in found]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        return Invalid(f"two providers are named {twice[0]}")
    return tuple(sorted(found, key=lambda spec: spec.name))
