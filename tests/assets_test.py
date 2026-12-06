"""Asset data file names, rename rules, and on-demand zips (§8.1, D36)."""

import re

import pytest

from stacfs.assets.fields import fields
from stacfs.assets.mime import extension
from stacfs.assets.named import named
from stacfs.assets.ondemand import ondemand
from stacfs.assets.rule import Rule
from stacfs.assets.tabulate import tabulate
from stacfs.invalid import Invalid

WHERE = ("ms_planetary_computer", "sentinel-2-l2a")
CDSE = "copernicus_dataspace"
ZIP = (
    "https://download.dataspace.copernicus.eu/odata/v1/"
    "Products(1765043e-0a90-53e1-b0ca-931e3dee10db)/$value"
)


@pytest.mark.parametrize(
    ("href", "mime", "ext"),
    [
        ("https://a/x/B04.tif?st=1&sig=2", None, "tif"),
        ("s3://b/GRANULE/B04_10m.jp2", "image/jp2", "jp2"),
        (ZIP, "application/zip", "zip"),
        ("https://a/x/data", "image/tiff; application=geotiff", "tif"),
        ("https://a/x/data", "IMAGE/TIFF;application=geotiff ", "tif"),
        ("https://a/x/a.tif%3F", "text/plain", "txt"),
        ("https://a/x/data", "application/x-unknown", "bin"),
        ("https://[x/a.tif", None, "bin"),
        (None, None, "bin"),
    ],
)
def test_extension(href: object, mime: object, ext: str) -> None:
    assert extension(href, mime) == ext


@pytest.mark.parametrize(
    ("key", "href", "name"),
    [
        ("B04", "https://a/B04.tif", "B04.tif"),
        ("visual.TIF", "https://a/v.tif", "visual.TIF"),
        ("a/b", "https://a/x.tif", "a%2Fb.tif"),
        ("x" * 300, "https://a/x.tif", None),
    ],
)
def test_default_names(key: str, href: str, name: str | None) -> None:
    got = named(key, {"href": href}, (), WHERE)
    if name is None:
        assert len(got.encode()) <= 255
        assert "~" in got
    else:
        assert got == name


RULE = Rule(
    re.compile(r"IMG_DATA_Band_(?P<band>B\d[0-9A])_(?P<res>\d+)m_.*"),
    "{band}_{res}m.{ext}",
    provider="copernicus_*",
    collection="sentinel-2-*",
)


def test_rules_apply_in_order_and_skip_missing_fields() -> None:
    asset = {"href": "s3://b/B04_10m.jp2", "eo:bands": [{"common_name": "red"}]}
    cdse = (CDSE, "sentinel-2-l2a")
    key = "IMG_DATA_Band_B04_10m_Tile1_Data"
    assert named(key, asset, (RULE,), cdse) == "B04_10m.jp2"
    assert named(key, asset, (RULE,), WHERE) == f"{key}.jp2"
    common = Rule(re.compile(".*"), "{common_name}.{ext}")
    missing = Rule(re.compile("(?P<x>z)?.*"), "{x}.{ext}")
    assert named("B04", asset, (missing, common), cdse) == "red.jp2"
    assert named("B04", {"href": "s3://b/a.jp2"}, (missing, common), cdse) == "B04.jp2"
    stac11 = {"href": "s3://b/a.jp2", "bands": [{"eo:common_name": "nir"}]}
    assert named("B08", stac11, (common,), cdse) == "nir.jp2"
    assert named("k" * 1025, asset, (common,), cdse).startswith("k")


@pytest.mark.parametrize(
    ("template", "result"),
    [
        ("{band}_{res}m.{ext}", frozenset({"band", "res", "ext"})),
        ("plain", frozenset()),
        ("{{literal}}", frozenset()),
        ("{x.y}", None),
        ("{x[0]}", None),
        ("{}", None),
        ("{x!r}", None),
        ("{x:>4}", None),
        ("{x", None),
    ],
)
def test_template_fields(template: str, result: frozenset[str] | None) -> None:
    got = fields(template)
    if result is None:
        assert isinstance(got, Invalid)
    else:
        assert got == result


@pytest.mark.parametrize(
    ("provider", "href", "hidden"),
    [
        (CDSE, ZIP, True),
        ("earth_search", ZIP, False),
        (CDSE, ZIP.replace("1765043e", "1765043E"), False),
        (CDSE, ZIP + "?x=1", False),
        (CDSE, ZIP.replace("https", "http", 1), False),
        (CDSE, ZIP.replace("/$value", "/Nodes(a)/$value"), False),
        (CDSE, ZIP.removesuffix("/$value"), False),
        (CDSE, ZIP.replace("$value", "value"), False),
        (CDSE, ZIP.replace("$value", "@value"), False),
        (CDSE, ZIP.replace("$value", "%24value"), False),
        (CDSE, ZIP + "/", False),
        (
            CDSE,
            "https://zipper.dataspace.copernicus.eu/odata/v1/Products(1)/$value",
            False,
        ),
        (CDSE, None, False),
    ],
)
def test_ondemand(provider: str, href: object, hidden: bool) -> None:
    assert ondemand(provider, href) is hidden


def test_table_hides_zips_and_drops_shared_names() -> None:
    assets = {
        "Product": {"href": ZIP, "type": "application/zip"},
        "a": {"href": "https://x/one.tif"},
        "a.tif": {"href": "https://x/two.tif"},
        "b": {"href": "https://x/b.jp2"},
        "bad": "not an asset",
    }
    where = (CDSE, "sentinel-2-l2a")
    hidden = tabulate(assets, (), where, zips=False)
    assert hidden.keys == ("a", "a.tif", "b")
    assert dict(hidden.files) == {"b.jp2": "b"}
    assert hidden.clashes == (
        "assets a, a.tif share the name a.tif; none is listed under it",
    )
    shown = tabulate(assets, (), where, zips=True)
    assert shown.keys == ("Product", "a", "a.tif", "b")
    assert shown.files["Product.zip"] == "Product"
    assert not tabulate([], (), where, zips=True).keys


@pytest.mark.parametrize(
    ("roles", "shown"),
    [
        (["tiles"], False),
        (["data", "tiles"], False),
        (["overview"], True),
        (["tile"], True),
        ("tiles", True),
        (None, True),
    ],
)
def test_tile_services_are_hidden(roles: object, shown: bool) -> None:
    assets = {"tilejson": {"href": "https://x/tilejson.json", "roles": roles}}
    table = tabulate(assets, (), WHERE, zips=True)
    assert (table.keys, dict(table.files)) == (
        (("tilejson",), {"tilejson.json": "tilejson"}) if shown else ((), {})
    )


@pytest.mark.parametrize(
    ("packed", "unzip", "folders", "files"),
    [
        (None, False, {}, {"Product.zip": "Product", "x.zip": "x", "b.jp2": "b"}),
        ("Product", False, {"Product": "Product"}, {"x.zip": "x", "b.jp2": "b"}),
        (None, True, {"Product.zip": "Product", "x.zip": "x"}, {"b.jp2": "b"}),
    ],
)
def test_packed_products_become_folders(
    packed: str | None, *, unzip: bool, folders: dict[str, str], files: dict[str, str]
) -> None:
    assets = {
        "Product": {"href": ZIP, "type": "application/zip"},
        "x": {"href": "https://x/x.zip"},
        "b": {"href": "https://x/b.jp2"},
    }
    found = tabulate(assets, (), (CDSE, "c"), zips=True, packed=packed, unzip=unzip)
    assert (dict(found.folders), dict(found.files)) == (folders, files)
