"""One enabled provider (§3.1)."""

from dataclasses import dataclass, field
from pathlib import Path

from stacfs.assets.rule import Rule
from stacfs.net.reach import Reach
from stacfs.vrt.fill import Fill


@dataclass(frozen=True)
class Spec:
    """A provider of the namespace.

    :ivar name: The directory name under the mount root.
    :ivar target: The root URL, or the path of a local root document.
    :ivar api: Whether the root is known to be a STAC API; a mapped provider
        is detected on first access.
    :ivar titles: Whether collection directories are named by title (D33).
    :ivar rules: The asset rename rules of a built-in record (§8.1).
    :ivar bands: The band table: of the config, then of a built-in record (§8.5).
    :ivar reach: The category of the root, decided at mount (§9.3).
    """

    name: str
    target: str | Path
    api: bool = False
    titles: bool = False
    rules: tuple[Rule, ...] = ()
    bands: tuple[Fill, ...] = ()
    reach: Reach = field(default=Reach.PUBLIC, compare=False)
