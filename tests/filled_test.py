"""Band types from a trusted table, for assets without them (§8.5)."""

import re

from stacfs.backends.doc import Doc
from stacfs.vrt.fill import Fill
from stacfs.vrt.filled import filled

WHERE = ("mpc", "sentinel-2-l2a")
UINT16 = Fill(re.compile(r"B0\d"), (("uint16", 0),), collection="sentinel-2-*")
BYTE = Fill(re.compile(r"image|B0\d"), (("uint8", None),))


def item(**assets: Doc) -> Doc:
    return {"id": "i", "properties": {}, "assets": assets}


def named(*names: str) -> Doc:
    return {"href": "https://x/a.tif", "eo:bands": [{"name": n} for n in names]}


def test_the_first_matching_fill_types_each_band() -> None:
    doc = item(B02=named("B02"), image=named("r", "g", "b", "n"))
    found = filled(doc, ("B02", "image"), (UINT16, BYTE), WHERE)
    assets = found.doc["assets"]
    assert isinstance(assets, dict)
    assert assets["B02"]["raster:bands"] == [{"data_type": "uint16", "nodata": 0}]
    assert assets["image"]["raster:bands"] == [{"data_type": "uint8"}] * 4
    assert found.filled == frozenset({"B02", "image"})
    assert found.keys == ("B02", "image")


def test_the_item_document_is_not_changed() -> None:
    doc = item(B02=named("B02"))
    filled(doc, ("B02",), (UINT16,), WHERE)
    assert doc == item(B02=named("B02"))


def test_typed_assets_keep_their_own_types() -> None:
    typed = named("B02") | {"raster:bands": [{"data_type": "int16"}]}
    found = filled(item(B02=typed), ("B02",), (UINT16,), WHERE)
    assert found.doc["assets"] == {"B02": typed}
    assert not found.filled


def test_globs_and_full_keys_must_match() -> None:
    doc = item(B02=named("B02"), B02x=named("x"))
    found = filled(doc, ("B02", "B02x"), (UINT16,), ("mpc", "landsat"))
    assert not found.filled
    found = filled(doc, ("B02", "B02x"), (UINT16,), WHERE)
    assert found.filled == frozenset({"B02"})


def test_an_asset_without_band_names_gets_one_band() -> None:
    doc = item(data={"href": "https://x/dem.tif"})
    found = filled(
        doc, ("data",), (Fill(re.compile("data"), (("float32", None),)),), WHERE
    )
    assert found.doc["assets"] == {
        "data": {
            "href": "https://x/dem.tif",
            "raster:bands": [{"data_type": "float32"}],
        }
    }


def test_a_table_of_several_bands_is_used_as_is() -> None:
    fill = Fill(re.compile("visual"), (("uint8", 0),) * 3)
    found = filled(item(visual=named("v")), ("visual",), (fill,), WHERE)
    assets = found.doc["assets"]
    assert isinstance(assets, dict)
    assert assets["visual"]["raster:bands"] == [{"data_type": "uint8", "nodata": 0}] * 3


def test_overlong_keys_are_not_filled() -> None:
    long = "B0" + "1" * 2000
    doc = item(**{long: named("x")})
    found = filled(doc, (long,), (Fill(re.compile("B0.*"), (("uint8", None),)),), WHERE)
    assert not found.filled
