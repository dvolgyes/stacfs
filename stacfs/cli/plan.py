"""What the command line decided before the mount is assembled."""

from dataclasses import dataclass

from stacfs.auth.account import Account
from stacfs.config.model import Config
from stacfs.providers.spec import Spec


@dataclass(frozen=True)
class Plan:
    """The checked inputs of one mount.

    :ivar config: The parsed configuration.
    :ivar specs: The enabled providers.
    :ivar account: The Copernicus Data Space account, if configured.
    :ivar zips: Whether on-demand zips are shown (``--cdse-zip``, D36).
    """

    config: Config
    specs: tuple[Spec, ...]
    account: Account | None
    zips: bool
