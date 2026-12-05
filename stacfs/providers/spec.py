"""One enabled provider (§3.1)."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Spec:
    """A provider of the namespace.

    :ivar name: The directory name under the mount root.
    :ivar target: The root URL, or the path of a local root document.
    :ivar api: Whether the root is known to be a STAC API; a mapped provider
        is detected on first access.
    :ivar titles: Whether collection directories are named by title (D33).
    """

    name: str
    target: str | Path
    api: bool = False
    titles: bool = False
