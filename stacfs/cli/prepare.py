"""The checks of the command line and the config before a mount (§3.1, §9.2, D30)."""

from collections.abc import Mapping
from pathlib import Path

from stacfs.auth.sources import account
from stacfs.cli.envfiles import envfiles
from stacfs.cli.plan import Plan
from stacfs.cli.trust import trust
from stacfs.config.load import load
from stacfs.config.mapped import Mapped
from stacfs.config.model import Config
from stacfs.invalid import Invalid
from stacfs.providers.assemble import assemble
from stacfs.providers.builtins import BUILTINS


def prepare(
    *,
    config: Path | None,
    maps: tuple[str, ...],
    disabled: frozenset[str],
    login: tuple[str | None, str | None],
    zips: bool,
    env: Mapping[str, str],
    dotenv: bool,
    cwd: Path,
) -> Plan | Invalid:
    """Return the plan of a mount, or why the mount stops.

    A ``${NAME}`` of the config takes its value from ``env``, ``.env.local``,
    then ``.env`` of ``cwd``. The CDSE account is looked up only when its
    provider is enabled, in ``login``, then in the same three sources.
    Without ``dotenv``, the two files are not opened.

    Args:
        config: The config file, if given.
        maps: The ``--map NAME=TARGET`` values.
        disabled: Flags of disabled built-in providers.
        login: ``--cdse-user`` and ``--cdse-pass``.
        zips: ``--cdse-zip``.
        env: The process environment.
        dotenv: Whether ``.env.local`` and ``.env`` are read.
        cwd: The working directory.

    Returns:
        The plan, or the reason the mount stops.
    """
    sources = (env, *envfiles(cwd)) if dotenv else (env,)
    settings = Config() if config is None else load(config.read_text(), _first(sources))
    if isinstance(settings, Invalid):
        return Invalid(f"{config}: {settings.reason}")
    if config is not None:
        trust(config, settings.credentials)
    mapped = [_mapped(text) for text in maps]
    refused = next((m for m in mapped if isinstance(m, Invalid)), None)
    if refused is not None:
        return refused
    named = [m for m in mapped if isinstance(m, Mapped)]
    specs = assemble(disabled, [*named, *settings.providers], cwd)
    if isinstance(specs, Invalid):
        return specs
    found = None
    if BUILTINS["cdse"] in specs:
        found = account(*login, sources)
    if isinstance(found, Invalid):
        return found
    return Plan(settings, specs, found, zips)


def _first(sources: tuple[Mapping[str, str], ...]) -> dict[str, str]:
    found: dict[str, str] = {}
    for source in reversed(sources):
        found.update(source)
    return found


def _mapped(text: str) -> Mapped | Invalid:
    name, sep, target = text.partition("=")
    if not sep:
        return Invalid(f"--map {text}: expected NAME=TARGET")
    return Mapped.parse(name, target)
