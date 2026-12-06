"""The TIFF header check of VRT sources (§8.5)."""

import struct
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import pytest
import rasterio
from hypothesis import given
from hypothesis import strategies as st
from rasterio.io import MemoryFile
from rasterio.transform import Affine

from stacfs.invalid import Invalid
from stacfs.vrt.agrees import agrees
from stacfs.vrt.band import Band
from stacfs.vrt.grid import Grid
from stacfs.vrt.header import header
from stacfs.vrt.layout import Layout

GRID = Grid("EPSG:32633", 0.0, 70.0, 10.0, -10.0, 9, 7)


def tiff(
    dtype: str = "uint16",
    count: int = 1,
    nodata: float | None = None,
    **options: str,
) -> bytes:
    """Return a 9×7 GeoTIFF that GDAL writes, with GDAL creation ``options``."""
    profile: dict[str, Any] = {
        "driver": "GTiff",
        "width": 9,
        "height": 7,
        "count": count,
        "dtype": dtype,
        "nodata": nodata,
        "crs": "EPSG:32633",
        "transform": Affine(10, 0, 0, 0, -10, 70),
    } | options
    with TemporaryDirectory() as root:
        path = Path(root) / "t.tif"
        with rasterio.open(path, "w", **profile) as ds:
            ds.write(np.zeros((count, 7, 9), dtype=dtype))
        return path.read_bytes()


@pytest.mark.parametrize(
    ("dtype", "gdal"),
    [
        ("uint8", "Byte"),
        ("int8", "Int8"),
        ("uint16", "UInt16"),
        ("int16", "Int16"),
        ("uint32", "UInt32"),
        ("int32", "Int32"),
        ("uint64", "UInt64"),
        ("int64", "Int64"),
        ("float32", "Float32"),
        ("float64", "Float64"),
        ("complex64", "CFloat32"),
        ("complex128", "CFloat64"),
    ],
)
def test_data_types(dtype: str, gdal: str) -> None:
    assert header(tiff(dtype)) == Layout(9, 7, 1, gdal, None)


@pytest.mark.parametrize(
    ("dtype", "bits", "gdal"),
    [
        ("uint8", "1", "Byte"),
        ("uint8", "4", "Byte"),
        ("uint16", "12", "UInt16"),
        ("uint16", "15", "UInt16"),
        ("uint32", "24", "UInt32"),
    ],
)
def test_packed_bits_widen_like_gdal(dtype: str, bits: str, gdal: str) -> None:
    data = tiff(dtype, NBITS=bits)
    with MemoryFile(data) as mem, mem.open() as ds:
        assert ds.dtypes[0] == dtype
    assert header(data) == Layout(9, 7, 1, gdal, None)


@pytest.mark.parametrize(
    "options",
    [
        {},
        {"BIGTIFF": "YES"},
        {"ENDIANNESS": "BIG"},
        {"TILED": "YES", "BLOCKXSIZE": "16", "BLOCKYSIZE": "16"},
    ],
)
def test_layouts(options: dict[str, str]) -> None:
    assert header(tiff("uint8", 4, 0, **options)) == Layout(9, 7, 4, "Byte", "0")


@pytest.mark.parametrize(("nodata", "text"), [(-9999, "-9999"), (float("nan"), "nan")])
def test_nodata_text(nodata: float, text: str) -> None:
    found = header(tiff("float32", nodata=nodata))
    assert isinstance(found, Layout)
    assert found.nodata == text


def test_a_cut_header_is_refused() -> None:
    data = tiff("uint8", 3, 0)
    found = [header(data[:n]) for n in range(400)]
    assert all(isinstance(f, Invalid) for f in found[:20])
    assert isinstance(found[-1], Layout)


@pytest.mark.parametrize(
    "data",
    [b"", b"GIF89a\0\0\0\0", b"II*\0\xff\xff\xff\xff", b"II+\0\x04\0\0\0" + bytes(8)],
)
def test_not_a_tiff(data: bytes) -> None:
    assert isinstance(header(data), Invalid)


def test_mixed_samples_are_refused() -> None:
    entries = [
        (256, 3, 1, 9),
        (257, 3, 1, 7),
        (277, 3, 1, 2),
        (258, 3, 2, 8 | 16 << 16),
    ]
    data = b"II*\0" + struct.pack("<IH", 8, len(entries))
    data += b"".join(struct.pack("<HHII", *e) for e in entries) + bytes(4)
    found = header(data)
    assert isinstance(found, Invalid)
    assert "different" in found.reason


@given(st.binary(max_size=600))
def test_any_bytes_give_a_result(data: bytes) -> None:
    assert isinstance(header(data), Layout | Invalid)


@given(st.binary(min_size=8, max_size=600))
def test_any_directory_gives_a_result(rest: bytes) -> None:
    assert isinstance(header(b"II*\0\x08\0\0\0" + rest), Layout | Invalid)
    assert isinstance(header(b"MM\0+\0\x08\0\0" + bytes(4) + rest), Layout | Invalid)


def test_the_reader_agrees_with_gdal() -> None:
    data = tiff("int16", 2, -1, BIGTIFF="YES")
    with MemoryFile(data) as mem, mem.open() as ds:
        assert header(data) == Layout(
            ds.width, ds.height, ds.count, "Int16", f"{ds.nodata:g}"
        )


def bands(
    count: int = 1, dtype: str = "UInt16", nodata: str | None = "0"
) -> tuple[Band, ...]:
    return tuple(
        Band("B04", "../assets/B04/data.tif", i + 1, dtype, nodata, None, GRID)
        for i in range(count)
    )


def test_agreement() -> None:
    assert agrees(Layout(9, 7, 1, "UInt16", "0"), bands()) is None
    assert agrees(Layout(9, 7, 1, "UInt16", "0.0"), bands()) is None
    assert agrees(Layout(9, 7, 3, "Byte", None), bands(3, "Byte", None)) is None
    assert agrees(Layout(9, 7, 1, "Float32", "nan"), bands(1, "Float32", "nan")) is None


@pytest.mark.parametrize(
    ("layout", "words"),
    [
        (Layout(9, 7, 2, "UInt16", "0"), "2 bands"),
        (Layout(9, 7, 1, "Byte", "0"), "Byte"),
        (Layout(8, 7, 1, "UInt16", "0"), "8x7"),
        (Layout(9, 7, 1, "UInt16", None), "nodata"),
        (Layout(9, 7, 1, "UInt16", "1"), "nodata"),
        (Layout(9, 7, 1, "UInt16", "evil\n"), "nodata"),
    ],
)
def test_disagreement_is_named(layout: Layout, words: str) -> None:
    found = agrees(layout, bands())
    assert isinstance(found, Invalid)
    assert found.reason.startswith("B04: ")
    assert words in found.reason
    assert "evil" not in found.reason


def test_nodata_only_in_the_file_disagrees() -> None:
    assert isinstance(
        agrees(Layout(9, 7, 1, "UInt16", "0"), bands(nodata=None)), Invalid
    )
