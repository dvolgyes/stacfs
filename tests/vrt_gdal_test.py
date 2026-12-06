"""GDAL reads the VRT documents of §8.5 over real GeoTIFF files."""

from pathlib import Path

import numpy as np
import pytest
import rasterio
from rasterio.enums import ColorInterp
from rasterio.transform import Affine
from rasterio.windows import Window

from stacfs.backends.doc import Doc
from stacfs.vrt.build import build

UTM = "EPSG:32633"
WEST, NORTH = 300_000, 5_000_000


def asset(
    root: Path,
    key: str,
    pixels: np.ndarray,
    *,
    size: int = 10,
    shift: int = 0,
    common: str | None = None,
) -> Doc:
    """Write ``pixels`` (bands, rows, cols) as the asset file and return its STAC asset."""
    count, rows, cols = pixels.shape
    corner = (WEST + shift, 0, NORTH - shift)
    path = root / "assets" / key / "data.tif"
    path.parent.mkdir(parents=True)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=cols,
        height=rows,
        count=count,
        dtype=pixels.dtype,
        crs=UTM,
        transform=Affine(size, 0, corner[0], 0, -size, corner[2]),
        nodata=0,
    ) as out:
        out.write(pixels)
    found: Doc = {
        "href": f"https://x/{key}.tif",
        "type": "image/tiff; application=geotiff",
        "proj:code": UTM,
        "proj:shape": [rows, cols],
        "proj:transform": [size, 0, corner[0], 0, -size, corner[2]],
        "raster:bands": [{"data_type": str(pixels.dtype), "nodata": 0}] * count,
    }
    if common:
        found["eo:bands"] = [{"name": common, "common_name": common}]
    return found


def pixels(seed: int, shape: tuple[int, ...], dtype: str = "uint16") -> np.ndarray:
    """Return nonzero test pixels, so that nodata marks only uncovered cells."""
    return np.random.default_rng(seed).integers(1, 100, shape).astype(dtype)


def opened(root: Path, assets: dict[str, Doc]) -> rasterio.DatasetReader:
    doc: Doc = {"type": "Feature", "id": "i", "properties": {}, "assets": assets}
    vrt = build(doc, list(assets), str)
    assert isinstance(vrt, bytes), vrt
    path = root / "vrt" / "x.vrt"
    path.parent.mkdir()
    _ = path.write_bytes(vrt)
    return rasterio.open(path)


@pytest.mark.parametrize("dtype", ["uint8", "int16", "uint16", "float32"])
def test_one_grid_reads_every_source_unchanged(tmp_path: Path, dtype: str) -> None:
    red, nir = pixels(1, (1, 4, 5), dtype), pixels(2, (1, 4, 5), dtype)
    assets = {
        "red": asset(tmp_path, "red", red, common="red"),
        "nir": asset(tmp_path, "nir", nir),
    }
    with opened(tmp_path, assets) as ds:
        assert ds.crs.to_epsg() == 32633
        assert ds.transform == Affine(10, 0, WEST, 0, -10, NORTH)
        assert (ds.count, ds.height, ds.width) == (2, 4, 5)
        assert ds.dtypes == (dtype, dtype)
        assert ds.nodatavals == (0, 0)
        assert ds.colorinterp[0] == ColorInterp.red
        assert np.array_equal(ds.read(), np.concatenate([red, nir]))


def test_a_coarser_source_is_repeated_onto_the_finest_grid(tmp_path: Path) -> None:
    fine, coarse = pixels(3, (1, 4, 4)), pixels(4, (1, 2, 2))
    assets = {
        "fine": asset(tmp_path, "fine", fine),
        "coarse": asset(tmp_path, "coarse", coarse, size=20),
    }
    with opened(tmp_path, assets) as ds:
        assert (ds.height, ds.width) == (4, 4)
        assert ds.res == (10, 10)
        assert np.array_equal(ds.read(1), fine[0])
        assert np.array_equal(ds.read(2), coarse[0].repeat(2, 0).repeat(2, 1))


def test_shifted_sources_fill_their_part_of_the_union(tmp_path: Path) -> None:
    a, b = pixels(5, (1, 4, 4)), pixels(6, (1, 4, 4))
    assets = {"a": asset(tmp_path, "a", a), "b": asset(tmp_path, "b", b, shift=20)}
    with opened(tmp_path, assets) as ds:
        assert (ds.height, ds.width) == (6, 6)
        want = np.zeros((2, 6, 6), "uint16")
        want[0, :4, :4] = a[0]
        want[1, 2:, 2:] = b[0]
        assert np.array_equal(ds.read(), want)


def test_a_multiband_source_keeps_its_band_order(tmp_path: Path) -> None:
    rgb = pixels(7, (3, 3, 3), "uint8")
    with opened(tmp_path, {"visual": asset(tmp_path, "visual", rgb)}) as ds:
        assert np.array_equal(ds.read(), rgb)


def test_a_window_reads_only_its_cells(tmp_path: Path) -> None:
    big = pixels(8, (1, 64, 64))
    with opened(tmp_path, {"b": asset(tmp_path, "b", big)}) as ds:
        window = Window(10, 20, 5, 3)
        assert np.array_equal(ds.read(1, window=window), big[0, 20:23, 10:15])
