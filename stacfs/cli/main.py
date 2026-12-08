"""The ``stacfs`` command (§3.1, §9.2, §10, D30, D35, D36)."""

import os
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from typing import Unpack

import click
from loguru import logger

from stacfs.cli.access import epilog
from stacfs.cli.build import build
from stacfs.cli.launch import launch
from stacfs.cli.logs import logs
from stacfs.cli.options import Options
from stacfs.cli.prepare import prepare
from stacfs.disk.checked import checked
from stacfs.disk.home import home
from stacfs.disk.workdir import Workdir
from stacfs.early import early
from stacfs.errorlog import ErrorLog
from stacfs.invalid import Invalid
from stacfs.net.redact import redact
from stacfs.providers.builtins import BUILTINS

LEVELS = ("TRACE", "DEBUG", "INFO", "SUCCESS", "WARNING", "ERROR", "CRITICAL")


def _providers[F: Callable[..., None]](command: F) -> F:
    for flag, spec in reversed(tuple(BUILTINS.items())):
        option = click.option(
            f"--provider-{flag}/--no-provider-{flag}",
            default=True,
            help=f"Show the built-in provider {spec.name} (default: shown).",
        )
        command = option(command)
    return command


def _shown(target: str | Path) -> str:
    return redact(target) if isinstance(target, str) else str(target)


@click.command(
    help="Mount STAC catalogs at MOUNTPOINT as a directory tree.",
    epilog=epilog(),
    context_settings={"help_option_names": ["-h", "--help"]},
)
@click.argument(
    "mountpoint", type=click.Path(exists=True, file_okay=False, path_type=Path)
)
@click.option(
    "-c",
    "--config",
    type=click.Path(exists=True, dir_okay=False, path_type=Path),
    help="YAML config file.",
)
@click.option(
    "-m",
    "--map",
    "maps",
    multiple=True,
    metavar="NAME=TARGET",
    help="Add a provider: a STAC API, catalog, or collection URL or file. Repeatable.",
)
@_providers
@click.option("--cdse-user", metavar="USER", help="Copernicus Data Space username.")
@click.option("--cdse-pass", metavar="PASS", help="Copernicus Data Space password.")
@click.option(
    "--cdse-zip/--no-cdse-zip",
    default=False,
    help=(
        "Show the product zips that the Copernicus Data Space assembles"
        " per request (default: hidden)."
    ),
)
@click.option(
    "-e/-E",
    "--dot-env/--no-dot-env",
    default=True,
    help=(
        "Read .env.local and .env of the working directory for credentials"
        " and ${NAME} config values, or not (default: read)."
    ),
)
@click.option(
    "-C",
    "--cache-dir",
    type=click.Path(file_okay=False, path_type=Path),
    help="Disk cache directory  [default: $XDG_CACHE_HOME/stacfs]",
)
@click.option(
    "-f/-b",
    "--foreground/--background",
    default=False,
    help="Stay in the foreground, or detach (default).",
)
@click.option("-d", "--debug-fuse", is_flag=True, help="Print each FUSE request.")
@click.option(
    "-l", "--logfile", type=click.Path(dir_okay=False, path_type=Path), help="Log file."
)
@click.option(
    "-L",
    "--loglevel",
    type=click.Choice(LEVELS, case_sensitive=False),
    default="INFO",
    show_default=True,
    help="Lowest level logged.",
)
@click.pass_context
def main(ctx: click.Context, *, mountpoint: Path, **options: Unpack[Options]) -> None:
    """Mount STAC catalogs at MOUNTPOINT as a directory tree.

    In the background, log lines go to the display only until the mount
    detaches; after that, only the log file receives them.

    Args:
        ctx: The click context; it holds the ``--provider-{flag}`` values.
        mountpoint: An existing directory.
        **options: The named options.

    Raises:
        click.ClickException: When a check refuses the mount.
    """
    display = logs(options["logfile"], options["loglevel"])
    keep = early()
    disabled = frozenset(
        flag
        for flag in BUILTINS
        if not ctx.params[f"provider_{flag.replace('-', '_')}"]
    )
    plan = prepare(
        config=options["config"],
        maps=options["maps"],
        disabled=disabled,
        login=(options["cdse_user"], options["cdse_pass"]),
        zips=options["cdse_zip"],
        env=os.environ,
        dotenv=options["dot_env"],
        cwd=Path.cwd(),
    )
    if isinstance(plan, Invalid):
        raise click.ClickException(plan.reason)
    root = (options["cache_dir"] or home(os.environ, Path.home())).absolute()
    refused = checked(root, mountpoint)
    if refused is not None:
        raise click.ClickException(refused.reason)
    with ExitStack() as stack:
        work = Workdir(root)
        stack.callback(work.close)
        for gone in work.sweep():
            logger.info("removed the cache of an ended mount: {}", gone)
        log = ErrorLog(providers=(spec.name for spec in plan.specs))
        stack.callback(logger.remove, keep(log))
        ops = build(plan, work.path, stack, log)
        logger.info("mounting at {}", mountpoint)
        for spec in plan.specs:
            logger.info("provider {}: {}", spec.name, _shown(spec.target))
        if not options["foreground"]:
            logger.info(
                "running in the background; -f/--foreground keeps it in the foreground"
            )
            logger.remove(display)
        launch(
            ops,
            mountpoint,
            foreground=options["foreground"],
            debug=options["debug_fuse"],
        )
