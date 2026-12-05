"""Object projection: one file per key, fixed names win, hrefs redacted (§7, §8.6)."""

import json

import pytest

from stacfs.names.registry import Names
from stacfs.project.files import files
from stacfs.project.keys import keys
from stacfs.project.levels import LEVELS
from stacfs.project.redacted import redacted
from stacfs.project.text import text

SIGNED = "https://acct.blob.core.windows.net/c/B04.tif?sig=secret&se=2026"  # pragma: allowlist secret
SHOWN = "https://acct.blob.core.windows.net/c/B04.tif?sig=REDACTED&se=REDACTED"


@pytest.mark.parametrize(
    ("value", "content"),
    [
        ("plain text", b"plain text\n"),
        ("Zürich", "Zürich\n".encode()),
        (12.4, b"12.4\n"),
        (3, b"3\n"),
        (True, b"true\n"),
        (None, b"null\n"),
        ([1, 2], b"[\n  1,\n  2\n]\n"),
        ({"é": 1}, '{\n  "é": 1\n}\n'.encode()),
    ],
)
def test_text(value: object, content: bytes) -> None:
    assert text(value) == content


def test_redacted_reaches_every_href() -> None:
    doc = {
        "links": [{"rel": "self", "href": SIGNED}],
        "assets": {"B04": {"href": SIGNED, "alternate": {"s3": {"href": SIGNED}}}},
        "description": SIGNED,
        "href": 5,
    }
    assert redacted(doc) == {
        "links": [{"rel": "self", "href": SHOWN}],
        "assets": {"B04": {"href": SHOWN, "alternate": {"s3": {"href": SHOWN}}}},
        "description": SIGNED,
        "href": 5,
    }
    assert redacted(SIGNED, key="href") == SHOWN


def test_keys_names_and_precedence() -> None:
    found = keys(
        {
            "eo:cloud_cover": 12.4,
            ".hidden": "x",
            "bbox": [0, 1, 2, 3],
            "a": [1],
            "a.json": "second",
            "item.json": "loses",
        },
        frozenset({"item.json"}),
        Names(),
    )
    assert found == {
        "eo:cloud_cover": b"12.4\n",
        "%2Ehidden": b"x\n",
        "bbox.json": text([0, 1, 2, 3]),
        "a.json": text([1]),
    }


def test_item_files() -> None:
    item = {
        "type": "Feature",
        "id": "S2A_1",
        "properties": {"datetime": "2024-01-01T00:00:00Z"},
        "links": [{"rel": "self", "href": SIGNED}],
        "assets": {"B04": {"href": SIGNED}},
        "B04.tif": "loses to the data file",
        "vrt": "loses to the vrt directory",
    }
    found = files(item, LEVELS["item"], Names(), taken=frozenset({"B04.tif"}))
    assert list(found) == ["item.json", "type", "id", "links.json"]
    full = json.loads(found["item.json"])
    assert full["assets"]["B04"]["href"] == SHOWN
    assert full["properties"] == item["properties"]
    assert SIGNED.encode() not in found["links.json"]


def test_collection_and_asset_files() -> None:
    coll = {
        "id": "sentinel-2-l2a",
        "description": "Level-2A",
        "summaries": {"gsd": [10]},
        "@next": "not a page link",
    }
    found = files(coll, LEVELS["collection"], Names())
    assert list(found) == ["collection.json", "id", "description", "%40next"]
    assert found["description"] == b"Level-2A\n"
    asset = {"href": SIGNED, "type": "image/tiff", "roles": ["data"], "size": 1}
    found = files(asset, LEVELS["asset"], Names(), taken=frozenset({"data.tif"}))
    assert found["href"] == f"{SHOWN}\n".encode()
    assert found["roles.json"] == text(["data"])
    assert "size" not in found
