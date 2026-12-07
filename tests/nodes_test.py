"""Nodes of the direct mapping: root, providers, collections, items, assets (§3, §4, §7, §8)."""

import json
from errno import EIO, ENOENT
from pathlib import Path

import pytest

from stacfs.assets.cog import NOTE
from stacfs.errors import StacError
from stacfs.net.reach import Reach
from stacfs.nodes.mount import Mount
from stacfs.nodes.payload import Payload
from tests.fakes import DATA, TIF, Refusing, cat, ls, make, node, using


@pytest.fixture
def mount(tmp_path: Path) -> Mount:
    return make(tmp_path)


def test_root_and_meta(mount: Mount) -> None:
    assert ls(mount, "/") == [".stac", "llms.txt", "cdse", "nbs"]
    assert ls(mount, "/.stac") == ["errors.log", "stats.json"]
    assert cat(mount, "/llms.txt") == b"# guide\n"
    assert cat(mount, "/.stac/errors.log") == b""


def test_stats_count_the_blocks_that_reads_fetch(mount: Mount) -> None:
    before = json.loads(cat(mount, "/.stac/stats.json"))["blocks"]
    for _ in range(2):
        assert mount.readers[Reach.PUBLIC].read(TIF, 0, len(DATA), len(DATA)) == DATA
    after = json.loads(cat(mount, "/.stac/stats.json"))["blocks"]
    assert (before["fetched"], before["hits"]) == (0, 0)
    assert (after["fetched"], after["hits"]) == (1, 1)


def test_provider(mount: Mount) -> None:
    assert ls(mount, "/cdse") == [
        "catalog.json",
        "conformance.txt",
        "status.jsonl",
        "a%2Fb",
        "other",
    ]
    assert (
        cat(mount, "/cdse/conformance.txt") == b"https://api.stacspec.org/v1.0.0/core\n"
    )
    assert ls(mount, "/nbs") == ["catalog.json", "status.jsonl", "T", "Nice"]
    assert b'"id": "root"' in cat(mount, "/nbs/catalog.json")
    assert ls(mount, "/nbs/Nice") == ls(mount, "/cdse/other")


def test_collection_precedence(mount: Mount) -> None:
    assert ls(mount, "/cdse/a%2Fb") == [
        "collection.json",
        "summaries",
        "assets",
        "type",
        "id",
        "title",
        "S2A_1",
        "%2Ehidden",
        "@page",
    ]
    assert cat(mount, "/cdse/a%2Fb/summaries/gsd.json") == b"[\n  10\n]\n"
    assert ls(mount, "/cdse/a%2Fb/assets/thumb") == [
        "asset.json",
        "href",
        "type",
        "size",
        "access",
        "data.tif",
    ]


def test_collection_with_a_title_hides_an_item(mount: Mount) -> None:
    assert cat(mount, "/cdse/a%2Fb/title") == b"T\n"


def test_item(mount: Mount) -> None:
    base = "/cdse/a%2Fb/S2A_1"
    assert ls(mount, base) == [
        "item.json",
        "properties",
        "assets",
        "vrt",
        "B04.tif",
        "B08.jp2",
        "nohref.png",
        "type",
        "id",
        "bbox.json",
        "links.json",
    ]
    assert cat(mount, f"{base}/properties/eo:cloud_cover") == b"12.4\n"
    assert b"secret" not in cat(mount, f"{base}/item.json")
    assert ls(mount, f"{base}/assets") == ["B04", "B08", "nohref"]
    assert cat(mount, f"{base}/assets/B04/href") == f"{TIF}?sig=REDACTED\n".encode()
    assert cat(mount, f"{base}/assets/B04/size") == f"{len(DATA)}\n".encode()
    assert cat(mount, f"{base}/assets/B04/access") == f"range\n{NOTE}".encode()


def test_data_files(mount: Mount) -> None:
    base = "/cdse/a%2Fb/S2A_1"
    tif = node(mount, f"{base}/B04.tif")
    assert tif == Payload(TIF + "?sig=secret", len(DATA))
    assert node(mount, f"{base}/assets/B08/data.jp2") == Payload(TIF, len(DATA))
    with pytest.raises(StacError) as err:
        node(mount, f"{base}/nohref.png")
    assert err.value.code == ENOENT


@pytest.mark.parametrize(
    "path",
    [
        "/cdse/a%2Fb/S2A_1/Product.zip",
        "/cdse/a%2Fb/S2A_1/assets/Product",
        "/cdse/a%2Fb/S2A_1/assets/Product/data.zip",
        "/cdse/a%2Fb/S2A_1/properties/nope",
        "/cdse/a%2Fb/S2A_1/item.json/x",
        "/cdse/a%2Fb/missing",
        "/cdse/missing",
        "/cdse/a%2Fb/collection.json/x",
        "/cdse/a%2Fb/@next",
        "/.stac/nope",
    ],
)
def test_missing(mount: Mount, path: str) -> None:
    with pytest.raises(StacError) as err:
        node(mount, path)
    assert err.value.code == ENOENT


def test_ondemand_zip_with_the_flag(tmp_path: Path) -> None:
    mount = make(tmp_path, zips=True)
    base = "/cdse/a%2Fb/S2A_1"
    assert "Product.zip" in ls(mount, base)
    assert "Product" in ls(mount, f"{base}/assets")


def test_unlistable_collection_is_eio(mount: Mount) -> None:
    with pytest.raises(StacError) as err:
        ls(using(mount, Refusing()), "/cdse/a%2Fb")
    assert err.value.code == EIO
