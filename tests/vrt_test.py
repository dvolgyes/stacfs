"""VRT documents built from STAC metadata (§8.5)."""

import xml.etree.ElementTree as ET

import pytest

from stacfs.backends.doc import Doc
from stacfs.invalid import Invalid
from stacfs.names.encode import encode
from stacfs.vrt.build import build
from stacfs.vrt.truecolor import true_color

UTM = "EPSG:32633"


def band(
    size: int = 10, common: str | None = None, dtype: str = "uint16", **extra: object
) -> Doc:
    """Return a one-band GeoTIFF asset on a 100 km square grid of ``size`` m pixels."""
    cells = 100_000 // size
    found: Doc = {
        "href": "https://x/b.tif?sig=s",
        "type": "image/tiff; application=geotiff",
        "proj:code": UTM,
        "proj:shape": [cells, cells],
        "proj:transform": [size, 0, 300_000, 0, -size, 5_000_000],
        "raster:bands": [{"data_type": dtype, "nodata": 0}],
    }
    if common:
        found["eo:bands"] = [{"name": common, "common_name": common}]
    return found | extra


def item(**assets: Doc) -> Doc:
    return {"type": "Feature", "id": "i", "properties": {}, "assets": assets}


def parse(doc: Doc, *keys: str) -> ET.Element:
    found = build(doc, keys, str)
    assert isinstance(found, bytes), found
    return ET.fromstring(found)


def reason(doc: Doc, *keys: str) -> str:
    found = build(doc, keys, str)
    assert isinstance(found, Invalid)
    return found.reason


def test_one_grid_gives_the_grid_and_mount_relative_sources() -> None:
    root = parse(item(red=band(), nir=band()), "nir", "red")
    assert root.attrib == {"rasterXSize": "10000", "rasterYSize": "10000"}
    assert root.findtext("SRS") == UTM
    assert root.findtext("GeoTransform") == "300000, 10, 0, 5000000, 0, -10"
    sources = [e.find("SimpleSource") for e in root.iter("VRTRasterBand")]
    names = [s.find("SourceFilename") for s in sources if s is not None]
    assert [(n.text, n.get("relativeToVRT")) for n in names if n is not None] == [
        ("../assets/nir/data.tif", "1"),
        ("../assets/red/data.tif", "1"),
    ]


def test_bands_carry_type_nodata_index_and_color() -> None:
    root = parse(item(red=band(common="red")), "red")
    (only,) = root.iter("VRTRasterBand")
    assert only.attrib == {"dataType": "UInt16", "band": "1"}
    assert only.findtext("NoDataValue") == "0"
    assert only.findtext("ColorInterp") == "Red"
    assert only.findtext("Description") == "red"
    assert only.findtext("SimpleSource/SourceBand") == "1"


def test_a_coarser_asset_is_scaled_onto_the_finest_grid() -> None:
    root = parse(item(fine=band(10), coarse=band(20)), "coarse", "fine")
    assert root.get("rasterXSize") == "10000"
    coarse = root.find("VRTRasterBand/SimpleSource")
    assert coarse is not None
    src, dst = coarse.find("SrcRect"), coarse.find("DstRect")
    assert src is not None
    assert dst is not None
    assert src.attrib == {"xOff": "0", "yOff": "0", "xSize": "5000", "ySize": "5000"}
    assert dst.attrib == {"xOff": "0", "yOff": "0", "xSize": "10000", "ySize": "10000"}


def test_offset_grids_span_their_union() -> None:
    east = band() | {"proj:transform": [10, 0, 310_000, 0, -10, 4_990_000]}
    root = parse(item(a=band(), b=east), "a", "b")
    assert root.attrib == {"rasterXSize": "11000", "rasterYSize": "11000"}
    dst = root.findall("VRTRasterBand/SimpleSource/DstRect")[1]
    assert (dst.get("xOff"), dst.get("yOff")) == ("1000", "1000")


def test_a_multiband_asset_gives_one_band_per_source_band() -> None:
    rgb = band(**{"raster:bands": [{"data_type": "uint8"}] * 3})
    root = parse(item(visual=rgb), "visual")
    found = [e.findtext("SimpleSource/SourceBand") for e in root.iter("VRTRasterBand")]
    assert found == ["1", "2", "3"]
    assert [e.get("band") for e in root.iter("VRTRasterBand")] == ["1", "2", "3"]


def test_item_fields_apply_where_the_asset_has_none() -> None:
    bare = {k: v for k, v in band().items() if not k.startswith("proj:")}
    doc = item(a=bare) | {
        "properties": {k: v for k, v in band().items() if "proj" in k}
    }
    assert parse(doc, "a").findtext("SRS") == UTM


def test_stac_1_1_bands() -> None:
    asset = {k: v for k, v in band().items() if k != "raster:bands"}
    asset["bands"] = [
        {"data_type": "float32", "nodata": "nan", "eo:common_name": "blue"}
    ]
    (only,) = parse(item(b=asset), "b").iter("VRTRasterBand")
    assert only.get("dataType") == "Float32"
    assert only.findtext("NoDataValue") == "nan"
    assert only.findtext("ColorInterp") == "Blue"


@pytest.mark.parametrize(
    ("code", "srs"),
    [
        ({"proj:epsg": 4326}, "EPSG:4326"),
        ({"proj:wkt2": 'GEOGCRS["WGS 84"]'}, 'GEOGCRS["WGS 84"]'),
    ],
)
def test_other_crs_fields(code: Doc, srs: str) -> None:
    asset = {k: v for k, v in band().items() if k != "proj:code"} | code
    assert parse(item(a=asset), "a").findtext("SRS") == srs


def test_catalog_text_is_escaped() -> None:
    root = parse(item(**{'a<&"b': band()}), 'a<&"b')
    assert root.findtext("VRTRasterBand/SimpleSource/SourceFilename") == (
        '../assets/a<&"b/data.tif'
    )


@pytest.mark.parametrize(
    ("change", "why"),
    [
        ({"proj:code": "EPSG:4326"}, "CRS"),
        ({"proj:code": "/etc/passwd"}, "CRS"),
        ({"proj:code": "http://x/crs"}, "CRS"),
        ({"proj:code": None}, "CRS"),
        ({"proj:transform": [10, 1, 0, 0, -10, 0]}, "proj:transform"),
        ({"proj:transform": [10, 0, 0, 0, 10, 0]}, "proj:transform"),
        ({"proj:transform": [10, 0, float("inf"), 0, -10, 0]}, "proj:transform"),
        ({"proj:shape": [0, 5]}, "proj:shape"),
        ({"proj:shape": [True, 5]}, "proj:shape"),
        ({"raster:bands": [{"data_type": "other"}]}, "data type"),
        ({"raster:bands": []}, "data type"),
        ({"raster:bands": [{"data_type": "uint8", "nodata": "x"}]}, "nodata"),
    ],
)
def test_unusable_metadata_is_refused(change: Doc, why: str) -> None:
    assert why in reason(item(a=band(), b=band() | change), "a", "b")


@pytest.mark.parametrize(
    "wkt", ["/vsicurl/http://x/crs", "EPSG:4326", 'GEOGCRS["\x00"]']
)
def test_wkt_must_be_a_crs_text(wkt: str) -> None:
    asset = {k: v for k, v in band().items() if k != "proj:code"} | {"proj:wkt2": wkt}
    assert "proj:wkt2" in reason(item(a=asset), "a")


def test_a_refusal_names_the_encoded_key() -> None:
    found = build(item(**{"x/y": band() | {"proj:shape": None}}), ("x/y",), encode)
    assert isinstance(found, Invalid)
    assert "x%2Fy" in found.reason


def test_true_color_prefers_the_finest_grid() -> None:
    assets = {
        "B04_20m": band(20, "red"),
        "B04_10m": band(10, "red"),
        "B03": band(10, "green"),
        "B02": band(10, "blue"),
        "B08": band(10, "nir"),
    }
    assert true_color(item(**assets), tuple(assets)) == ("B04_10m", "B03", "B02")


@pytest.mark.parametrize(
    "assets",
    [
        {"r": band(common="red"), "g": band(common="green")},
        {
            "r": band(common="red"),
            "g": band(common="green"),
            "b": band(common="blue") | {"proj:code": None},
        },
    ],
)
def test_no_true_color_without_three_usable_bands(assets: dict[str, Doc]) -> None:
    assert true_color(item(**assets), tuple(assets)) is None


def test_true_color_uses_only_the_given_keys() -> None:
    doc = item(r=band(common="red"), g=band(common="green"), b=band(common="blue"))
    assert true_color(doc, ("r", "g")) is None
