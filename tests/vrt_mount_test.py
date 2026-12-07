"""The ``vrt/`` directory of an item (§8.5)."""

import xml.etree.ElementTree as ET
from errno import ENOENT
from pathlib import Path

import pytest

from stacfs.backends.doc import Doc
from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from tests.fakes import Backend, cat, logged, ls, make, node, using
from tests.vrt_test import band

BASE = "/cdse/a%2Fb/geo"


class Geo(Backend):
    """Serves item ``geo`` with the given assets."""

    assets: dict[str, Doc]

    def __init__(self, assets: dict[str, Doc]) -> None:
        super().__init__()
        self.assets = assets

    def item(self, cid: str, iid: str) -> Doc | None:
        if iid != "geo":
            return super().item(cid, iid)
        return {"type": "Feature", "id": "geo", "properties": {}, "assets": self.assets}


RGB = {
    "B04": band(common="red"),
    "B03": band(common="green"),
    "B02": band(common="blue"),
    "a+b": band(),
}


def mounted(tmp_path: Path, assets: dict[str, Doc]) -> Mount:
    return using(make(tmp_path), Geo(assets))


def sources(data: bytes) -> list[str | None]:
    return [e.text for e in ET.fromstring(data).iter("SourceFilename")]


def test_true_color_is_listed_known_and_read(tmp_path: Path) -> None:
    mount = mounted(tmp_path, RGB)
    assert "vrt" in ls(mount, BASE)
    assert ls(mount, f"{BASE}/vrt") == ["true_color.vrt"]
    folder = node(mount, f"{BASE}/vrt")
    assert isinstance(folder, Folder)
    assert folder.known() == {
        "true_color.vrt": node(mount, f"{BASE}/vrt/true_color.vrt")
    }
    assert sources(cat(mount, f"{BASE}/vrt/true_color.vrt")) == [
        f"../assets/{k}/data.tif" for k in ("B04", "B03", "B02")
    ]


def test_a_combination_resolves_with_plus_written_as_2b(tmp_path: Path) -> None:
    mount = mounted(tmp_path, RGB)
    found = cat(mount, f"{BASE}/vrt/B02+a%2Bb+B02.vrt")
    assert sources(found) == [f"../assets/{k}/data.tif" for k in ("B02", "a+b", "B02")]


@pytest.mark.parametrize(
    "name", ["B02+none.vrt", "B02", "B02+.vrt", "true_color.vrt/x", "a+b.vrt"]
)
def test_unknown_names_do_not_exist_and_log_nothing(tmp_path: Path, name: str) -> None:
    mount = mounted(tmp_path, RGB)
    with pytest.raises(StacError) as err:
        node(mount, f"{BASE}/vrt/{name}")
    assert err.value.code == ENOENT
    assert not logged(mount.log)


def test_an_unbuildable_vrt_does_not_exist_and_says_why(tmp_path: Path) -> None:
    assets = RGB | {"B02": band(common="blue") | {"proj:code": "EPSG:4326"}}
    mount = mounted(tmp_path, assets)
    assert not ls(mount, f"{BASE}/vrt")
    for name in ("true_color.vrt", "B04+B02.vrt"):
        with pytest.raises(StacError) as err:
            node(mount, f"{BASE}/vrt/{name}")
        assert err.value.code == ENOENT
        assert f"/a%2Fb/geo/vrt/{name}\tthe assets have different CRS" in logged(
            mount.log
        )


def test_without_assets_there_is_no_vrt_directory(tmp_path: Path) -> None:
    mount = mounted(tmp_path, {})
    assert "vrt" not in ls(mount, BASE)
    with pytest.raises(StacError):
        node(mount, f"{BASE}/vrt")


def test_the_item_listing_knows_the_vrt_directory(tmp_path: Path) -> None:
    folder = node(mounted(tmp_path, RGB), BASE)
    assert isinstance(folder, Folder)
    assert isinstance(folder.known()["vrt"], Folder)
    assert isinstance(node(mounted(tmp_path, RGB), f"{BASE}/vrt/B04.vrt"), Blob)
