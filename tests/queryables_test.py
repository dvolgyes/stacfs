"""The ``queryables.json`` files of providers and collections (§3, §6.4)."""

import json
from errno import ENOENT
from pathlib import Path

import pytest

from stacfs.backends.capabilities import Capabilities
from stacfs.backends.doc import Doc
from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from tests.fakes import QUERYABLES, Backend, cat, ls, make, node, using

FILES = ("/cdse/queryables.json", "/cdse/a%2Fb/queryables.json")


class Filtering(Backend):
    """An API with the ``filter`` extension; counts its queryables requests."""

    asked: int

    def __init__(self) -> None:
        super().__init__()
        self.asked = 0

    def capabilities(self) -> Capabilities:
        return Capabilities(core=True, search=True, filter=True)

    def queryables(self, cid: str | None) -> Doc | None:
        self.asked += 1
        return super().queryables(cid)


@pytest.fixture
def backend() -> Filtering:
    return Filtering()


@pytest.fixture
def mount(tmp_path: Path, backend: Filtering) -> Mount:
    return using(make(tmp_path), backend)


@pytest.mark.parametrize("path", FILES)
def test_listed_and_served_where_the_api_filters(mount: Mount, path: str) -> None:
    folder, name = path.rsplit("/", 1)
    assert name in ls(mount, folder)
    shown = json.loads(cat(mount, path))
    assert shown["properties"] == QUERYABLES["properties"]
    assert "token=t" not in cat(mount, path).decode()


def test_a_listing_does_not_fetch_them(mount: Mount, backend: Filtering) -> None:
    for path in FILES:
        ls(mount, path.rsplit("/", 1)[0])
    assert backend.asked == 0


@pytest.mark.parametrize(
    "path", ["/cdse/other/queryables.json", "/cdse/queryables.json/x"]
)
def test_missing_ones_do_not_exist(mount: Mount, path: str) -> None:
    with pytest.raises(StacError) as err:
        node(mount, path)
    assert err.value.code == ENOENT


@pytest.mark.parametrize("path", FILES)
def test_absent_without_the_filter_extension(tmp_path: Path, path: str) -> None:
    mount = make(tmp_path)
    assert "queryables.json" not in ls(mount, path.rsplit("/", 1)[0])
    with pytest.raises(StacError) as err:
        node(mount, path)
    assert err.value.code == ENOENT


class Shadowed(Filtering):
    """Has collections named like the fixed files of a provider."""

    def collections(self) -> tuple[Doc, ...]:
        named: tuple[Doc, ...] = ({"id": "queryables.json"}, {"id": "catalog.json"})
        return (*super().collections(), *named)


def test_fixed_files_hide_collections_of_the_same_name(tmp_path: Path) -> None:
    mount = using(make(tmp_path), Shadowed())
    names = ls(mount, "/cdse")
    assert names.count("queryables.json") == names.count("catalog.json") == 1
    folder = node(mount, "/cdse")
    assert isinstance(folder, Folder)
    assert isinstance(folder.known()["catalog.json"], Blob)
