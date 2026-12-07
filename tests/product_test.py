"""The unpacked product tree of the Copernicus Data Space (§8.7, D32)."""

from collections.abc import Mapping
from errno import EIO, ENOENT
from pathlib import Path

import pytest

from stacfs.backends.doc import Doc
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.payload import Payload
from stacfs.products.parse import parse
from stacfs.products.tree import tree
from tests.fakes import ZIP, logged, ls, make, node, with_tree

BASE = "/cdse/a%2Fb/S2A_1"
ROOT = ZIP.removesuffix("/$value")
SAFE = "S2A_X.SAFE"


def entry(name: object, size: object = 0, children: object = 0) -> Doc:
    return {"Name": name, "ContentLength": size, "ChildrenNumber": children}


LISTINGS: Mapping[str, Doc] = {
    f"{ROOT}/Nodes": {"result": [entry(SAFE, children=3)]},
    f"{ROOT}/Nodes({SAFE})/Nodes": {
        "result": [
            entry("manifest.safe", 69379),
            entry("GRANULE", children=1),
            entry("../evil", 5),
            entry("a b", 5),
            entry(".hidden", 5),
        ]
    },
    f"{ROOT}/Nodes({SAFE})/Nodes(GRANULE)/Nodes": {"result": [entry("B04.jp2", 7)]},
}


class Fetch:
    """Answers listings from a table and records the URLs.

    :ivar answers: URL to listing document.
    :ivar asked: The URLs, in order.
    """

    answers: Mapping[str, Doc]
    asked: list[str]

    def __init__(self, answers: Mapping[str, Doc]) -> None:
        self.answers = answers
        self.asked = []

    def __call__(self, url: str) -> Doc:
        self.asked.append(url)
        if url not in self.answers:
            raise StacError(EIO, "GET listing: HTTP 404")
        return self.answers[url]


@pytest.fixture
def fetch() -> Fetch:
    return Fetch(LISTINGS)


def mounted(tmp_path: Path, fetch: Fetch, *, zips: bool = False) -> Mount:
    return with_tree(make(tmp_path, zips=zips), tree(fetch, ttl=60.0))


def test_the_item_lists_the_tree_without_a_request(
    tmp_path: Path, fetch: Fetch
) -> None:
    mount = mounted(tmp_path, fetch, zips=True)
    names = ls(mount, BASE)
    assert "Product" in names
    assert "Product.zip" not in names
    assert "Product" in ls(mount, f"{BASE}/assets")
    folder = node(mount, BASE)
    assert isinstance(folder, Folder)
    assert folder.known()["Product"] == Folder(tuple)
    assert not fetch.asked


def test_the_tree_lists_plain_names_in_server_order(
    tmp_path: Path, fetch: Fetch
) -> None:
    mount = mounted(tmp_path, fetch)
    assert ls(mount, f"{BASE}/Product") == [SAFE]
    assert ls(mount, f"{BASE}/Product/{SAFE}") == ["manifest.safe", "GRANULE"]
    assert "3 entries are not listed" in logged(mount.log)
    assert "evil" not in logged(mount.log)


def test_known_entries_equal_their_lookups(tmp_path: Path, fetch: Fetch) -> None:
    mount = mounted(tmp_path, fetch)
    here = f"{BASE}/Product/{SAFE}"
    folder = node(mount, here)
    assert isinstance(folder, Folder)
    known = folder.known()
    assert set(known) == {"manifest.safe", "GRANULE"}
    for name, child in known.items():
        found = node(mount, f"{here}/{name}")
        assert (
            child == found if isinstance(child, Payload) else isinstance(found, Folder)
        )
    assert known["manifest.safe"] == Payload(
        f"{ROOT}/Nodes({SAFE})/Nodes(manifest.safe)/$value", 69379
    )


def test_each_listing_is_fetched_once(tmp_path: Path, fetch: Fetch) -> None:
    mount = mounted(tmp_path, fetch)
    for _ in range(3):
        ls(mount, f"{BASE}/Product/{SAFE}/GRANULE")
        node(mount, f"{BASE}/Product/{SAFE}/GRANULE/B04.jp2")
    assert sorted(fetch.asked) == sorted(LISTINGS)


@pytest.mark.parametrize(
    "rest",
    [
        "nope",
        f"{SAFE}/nope",
        f"{SAFE}/..%2Fevil",
        f"{SAFE}/a b",
        f"{SAFE}/.hidden",
        f"{SAFE}/manifest.safe/x",
    ],
)
def test_unlisted_names_do_not_exist(tmp_path: Path, fetch: Fetch, rest: str) -> None:
    mount = mounted(tmp_path, fetch)
    with pytest.raises(StacError) as err:
        node(mount, f"{BASE}/Product/{rest}")
    assert err.value.code == ENOENT
    assert set(fetch.asked) <= set(LISTINGS)


@pytest.mark.parametrize(
    ("zips", "hint"),
    [(True, "assets/Product/data.zip"), (False, "--cdse-zip")],
)
def test_a_failed_listing_is_eio_and_logs_the_way_to_the_zip(
    tmp_path: Path, *, zips: bool, hint: str
) -> None:
    mount = mounted(tmp_path, Fetch({}), zips=zips)
    with pytest.raises(StacError) as err:
        ls(mount, f"{BASE}/Product")
    assert err.value.code == EIO
    assert hint in logged(mount.log)


def test_without_a_tree_the_zip_rules_stay(tmp_path: Path) -> None:
    mount = make(tmp_path, zips=True)
    assert "Product" not in ls(mount, "/cdse/a%2Fb/S2A_1")
    assert "Product.zip" in ls(mount, "/cdse/a%2Fb/S2A_1")


@pytest.mark.parametrize(
    ("rows", "found"),
    [
        ([entry("a", 3), entry("d", children=2)], [("a", False, 3), ("d", True, 0)]),
        ([entry("x", -1)], []),
        ([entry("x", True)], []),
        ([entry(1)], []),
        ([entry("x" * 256)], []),
        (["x"], []),
    ],
)
def test_parse(rows: list[object], found: list[tuple[str, bool, int]]) -> None:
    listing = parse({"result": rows})
    assert not isinstance(listing, Invalid)
    assert [(e.name, e.folder, e.size) for e in listing.entries] == found
    assert listing.hidden == len(rows) - len(found)


def test_parse_refuses_a_document_without_a_result_list() -> None:
    assert isinstance(parse({"value": []}), Invalid)
