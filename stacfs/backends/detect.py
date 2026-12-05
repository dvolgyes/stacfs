"""The backend of a mapped provider, chosen from its root on first access (§3.1)."""

from collections.abc import Callable
from errno import EIO
from pathlib import Path

from stacfs.backends.api import Api
from stacfs.backends.capabilities import Capabilities
from stacfs.backends.cursor import Cursor
from stacfs.backends.doc import Doc
from stacfs.backends.page import Page
from stacfs.backends.protocol import Backend
from stacfs.backends.static import Static
from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.net.redact import redact
from stacfs.query.model import Query

_KINDS = ("Catalog", "Collection")


class Detected:
    """A provider that is a STAC API or a static catalog, as its root says.

    A root whose ``conformsTo`` lists STAC API Core selects the API backend;
    a Catalog or Collection selects the static backend; any other root fails
    the provider with ``EIO``. A local file is always a static catalog. The
    choice is kept for ``meta_ttl_seconds``; a failed request is not kept.

    :ivar _target: The URL or local path of the root.
    :ivar _api: Creates the API backend for a URL.
    :ivar _static: Creates the static backend.
    :ivar _chosen: The backend, or why the root is refused.
    """

    _target: str | Path
    _api: Callable[[str], Api]
    _static: Callable[[str | Path], Static]
    _chosen: Memo[str, Backend | str]

    def __init__(
        self,
        target: str | Path,
        api: Callable[[str], Api],
        static: Callable[[str | Path], Static],
        *,
        ttl: float = 300.0,
    ) -> None:
        """Create the provider; no request is sent before the first call.

        Args:
            target: The URL or local path of the root.
            api: Creates the API backend for a URL.
            static: Creates the static backend.
            ttl: Seconds the choice is kept.
        """
        self._target = target
        self._api = api
        self._static = static
        self._chosen = Memo(Bound(ttl=ttl, items=1))

    def backend(self) -> Backend:
        """Return the chosen backend.

        Returns:
            The API or static backend.

        Raises:
            StacError: When the root cannot be read or is no STAC root.
        """
        found = self._chosen.get("", self._choose)
        if isinstance(found, str):
            raise StacError(EIO, found)
        return found

    def root(self) -> Doc:
        """Return the root document of the chosen backend."""
        return self.backend().root()

    def capabilities(self) -> Capabilities:
        """Return the capabilities of the chosen backend."""
        return self.backend().capabilities()

    def collections(self) -> tuple[Doc, ...]:
        """Return the collections of the chosen backend."""
        return self.backend().collections()

    def collection(self, cid: str) -> Doc | None:
        """Return one collection of the chosen backend."""
        return self.backend().collection(cid)

    def item(self, cid: str, iid: str) -> Doc | None:
        """Return one item of the chosen backend."""
        return self.backend().item(cid, iid)

    def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
        """Return one search page of the chosen backend."""
        return self.backend().search(query, cursor)

    def queryables(self, cid: str | None) -> Doc | None:
        """Return the queryables of the chosen backend."""
        return self.backend().queryables(cid)

    def _choose(self) -> Backend | str:
        if isinstance(self._target, Path):
            return self._static(self._target)
        api = self._api(self._target)
        kind = api.root().get("type")
        if api.capabilities().core:
            return api
        if kind in _KINDS:
            return self._static(self._target)
        return (
            f"{redact(self._target)}: the root is no STAC API, Catalog, or Collection"
        )
