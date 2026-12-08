"""The Copernicus Data Space options of the ``stacfs`` command (D30, D36)."""

from typing import TypedDict


class Copernicus(TypedDict):
    """The values of the ``--cdse-*`` options.

    :ivar cdse_user: The username, if given.
    :ivar cdse_pass: The password, if given.
    :ivar cdse_zip: Whether the on-demand product zips are shown.
    """

    cdse_user: str | None
    cdse_pass: str | None
    cdse_zip: bool
