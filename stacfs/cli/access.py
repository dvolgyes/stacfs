"""The authentication section of ``stacfs --help`` (§3.1, §9.2)."""

from textwrap import wrap
from types import MappingProxyType

from stacfs.auth.sources import PASSWORD, USER
from stacfs.providers.builtins import BUILTINS

_ACCOUNT = (
    f"--cdse-user and --cdse-pass, or {USER} and {PASSWORD} in the environment,"
    " .env.local, or .env of the working directory; the first one found is used"
)
ACCESS = MappingProxyType(
    {
        "mpc": (
            "No account. An optional subscription key goes in a credentials"
            " entry of the config file: type planetary_computer,"
            " subscription_key."
        ),
        "earth-search": (
            "No account. naip and landsat-c2-l2 are requester-pays and need"
            " AWS credentials in a credentials entry of the config file: type"
            " aws_profile or storage."
        ),
        "cdse": (
            "Catalog and search need no account. Data needs a free account:"
            f" {_ACCOUNT}."
        ),
        "maap": "No account.",
        "nbs": "No account.",
    }
)
_OTHER = (
    "Other providers (--map, or the config file) get a credentials entry of"
    " the config file per URL prefix: type header, command, aws_profile,"
    " storage, or planetary_computer. ${NAME} in the config file takes its"
    " value from the environment, .env.local, or .env of the working"
    " directory; the first one found is used. --no-dot-env leaves both files"
    " unread."
)
_WIDTH = 76


def epilog() -> str:
    """Return how each built-in provider, then any other, gets its credentials.

    Returns:
        Paragraphs that click prints without rewrapping.
    """
    pad = max(len(spec.name) for spec in BUILTINS.values()) + 4
    rows = [
        line
        for flag, spec in BUILTINS.items()
        for line in wrap(
            ACCESS[flag],
            _WIDTH,
            initial_indent=f"  {spec.name}".ljust(pad),
            subsequent_indent=" " * pad,
        )
    ]
    built = "\n".join(("\b", "Authentication:", *rows))
    other = "\n".join(("\b", *wrap(_OTHER, _WIDTH)))
    return f"{built}\n\n{other}"
