"""One trusted band table entry (§8.5)."""

import re
from dataclasses import dataclass

type Nodata = float | str | None


@dataclass(frozen=True)
class Fill:
    """Band types for assets that have none, from a provider record or the config.

    :ivar key: Full match on the asset key.
    :ivar bands: The STAC data type and nodata value of each band. One band
        repeats for every band that the asset names.
    :ivar provider: Glob on the encoded provider name.
    :ivar collection: Glob on the encoded collection name.
    """

    key: re.Pattern[str]
    bands: tuple[tuple[str, Nodata], ...]
    provider: str = "*"
    collection: str = "*"
