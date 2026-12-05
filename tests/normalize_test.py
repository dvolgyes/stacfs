"""Normalization: absolute hrefs, local hrefs removed (D26, §9.3)."""

from pathlib import Path

import pytest

from stacfs.stac.normalize import normalize
from stacfs.stac.resolve import resolve

DOC = "https://stac.example/cat/sub/item.json"


@pytest.mark.parametrize(
    ("href", "base", "url"),
    [
        ("b.tif", DOC, "https://stac.example/cat/sub/b.tif"),
        ("../c.json", DOC, "https://stac.example/cat/c.json"),
        ("/root.json", DOC, "https://stac.example/root.json"),
        ("//other.example/x", DOC, "https://other.example/x"),
        ("?page=2", DOC, f"{DOC}?page=2"),
        ("https://cdn.example/a.tif", DOC, "https://cdn.example/a.tif"),
        ("b.tif", "s3://bucket/stac/item.json", "s3://bucket/stac/b.tif"),
        ("../b.tif", "gs://bucket/stac/x/item.json", "gs://bucket/stac/b.tif"),
        ("s3://bucket/k", DOC, "s3://bucket/k"),
        ("file:///etc/passwd", DOC, None),
        ("file:///etc/passwd", Path("/cat/root.json"), None),
        ("C:/data/x.tif", DOC, None),
        ("mailto:a@example.org", DOC, None),
        ("b.tif", Path("/cat/root.json"), None),
        ("/etc/passwd", Path("/cat/root.json"), None),
        (
            "https://cdn.example/a.tif",
            Path("/cat/root.json"),
            "https://cdn.example/a.tif",
        ),
        ("", DOC, None),
        (5, DOC, None),
    ],
)
def test_resolve(href: object, base: str | Path, url: str | None) -> None:
    assert resolve(href, base) == url


def test_hrefs_resolve_against_the_document_url_not_self() -> None:
    doc = {
        "links": [
            {"rel": "self", "href": "https://elsewhere.example/item.json"},
            {"rel": "parent", "href": "../collection.json"},
            {"rel": "root", "href": "file:///etc/passwd"},
            "junk",
        ],
        "assets": {
            "B04": {"href": "B04.tif", "type": "image/tiff"},
            "local": {"href": "/etc/passwd", "title": "t"},
            "nohref": {"title": "t"},
            "odd": 5,
        },
    }
    out = normalize(doc, "https://stac.example/c/i/item.json")
    assert out.doc["links"] == [
        {"rel": "self", "href": "https://elsewhere.example/item.json"},
        {"rel": "parent", "href": "https://stac.example/c/collection.json"},
        "junk",
    ]
    assert out.doc["assets"] == {
        "B04": {"href": "https://stac.example/c/i/B04.tif", "type": "image/tiff"},
        "local": {"href": "https://stac.example/etc/passwd", "title": "t"},
        "nohref": {"title": "t"},
        "odd": 5,
    }
    assert out.removed == ("links[2] (root)",)
    assert doc["links"][1] == {"rel": "parent", "href": "../collection.json"}


def test_local_root_keeps_only_remote_hrefs() -> None:
    doc = {
        "links": [
            {"rel": "child", "href": "./sub/catalog.json"},
            {"rel": "child", "href": "https://stac.example/c.json"},
        ],
        "assets": {
            "a": {
                "href": "/data/a.tif",
                "alternate": {
                    "s3": {"href": "s3://bucket/a.tif"},
                    "local": {"href": "a.tif"},
                    "bad": "x",
                },
            }
        },
    }
    out = normalize(doc, Path("/cat/root.json"))
    assert out.doc["links"] == [{"rel": "child", "href": "https://stac.example/c.json"}]
    assert out.doc["assets"] == {
        "a": {"alternate": {"s3": {"href": "s3://bucket/a.tif"}}}
    }
    assert out.removed == (
        "links[0] (child)",
        "assets/a",
        "assets/a alternate local",
        "assets/a alternate bad",
    )


def test_features_and_collections_are_normalized() -> None:
    page = {
        "type": "FeatureCollection",
        "features": [
            {"links": [], "assets": {"x": {"href": "x.tif"}}},
            {"assets": {"y": {"href": "file:///y"}}},
            "junk",
        ],
        "collections": [{"links": [{"rel": "items", "href": "c/items"}]}],
        "links": [{"rel": "next", "href": "search?page=2"}],
    }
    out = normalize(page, "https://api.example/v1/search")
    features = out.doc["features"]
    assert isinstance(features, list)
    assert features[0]["assets"]["x"]["href"] == "https://api.example/v1/x.tif"
    assert features[2] == "junk"
    collections = out.doc["collections"]
    assert isinstance(collections, list)
    assert collections[0]["links"][0]["href"] == "https://api.example/v1/c/items"
    assert out.doc["links"] == [
        {"rel": "next", "href": "https://api.example/v1/search?page=2"}
    ]
    assert out.removed == ("features[1].assets/y",)


@pytest.mark.parametrize(
    "href", ["http://[x/a", "//[x", "https://a＃b/", "https://a:99999/x"]
)
def test_unparsable_hrefs_are_removed(href: str) -> None:
    assert resolve(href, DOC) is None
    found = normalize(
        {"type": "Feature", "links": [{"href": href}], "assets": {"a": {"href": href}}},
        DOC,
    )
    assets = found.doc["assets"]
    assert isinstance(assets, dict)
    assert assets["a"] == {}
