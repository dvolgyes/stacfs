"""VRTs whose band types come from the band table, checked at open (§8.5)."""

import os
import re
from dataclasses import replace
from errno import EIO
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import rasterio
from rasterio.transform import Affine

from stacfs.backends.doc import Doc
from stacfs.net.measure import Measure
from stacfs.net.window import Window
from stacfs.nodes.mount import Mount
from stacfs.vrt.fill import Fill
from tests.fakes import Remote, logged, ls, make, using
from tests.fs_test import build, errno
from tests.vrt_mount_test import BASE, Geo
from tests.vrt_test import band

TABLE = (Fill(re.compile("B0[2-4]"), (("uint16", 0),)),)
COLORS = {"B04": "red", "B03": "green", "B02": "blue"}


def tiff(dtype: str = "uint16", nodata: float | None = 0) -> bytes:
    """Return a 10×10 GeoTIFF."""
    with TemporaryDirectory() as root:
        path = Path(root) / "t.tif"
        with rasterio.open(
            path,
            "w",
            driver="GTiff",
            width=10,
            height=10,
            count=1,
            dtype=dtype,
            nodata=nodata,
            crs="EPSG:32633",
            transform=Affine(10_000, 0, 300_000, 0, -10_000, 5_000_000),
        ) as ds:
            ds.write(np.zeros((1, 10, 10), dtype=dtype))
        return path.read_bytes()


class Files(Remote):
    """Answers ranges of the file named by the last part of the URL; counts reads."""

    files: dict[str, bytes]
    reads: list[str]

    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.reads = []

    def read(self, url: str, window: Window) -> bytes | None:
        name = url.rsplit("/", 1)[-1]
        self.reads.append(name)
        return self.files[name][window.start : window.stop]

    def size(self, url: str) -> Measure:
        return Measure(len(self.files[url.rsplit("/", 1)[-1]]))


def untyped(key: str) -> Doc:
    """Return a 10×10 asset with a common name and no band types, as on MPC."""
    found = band(size=10_000, common=COLORS.get(key)) | {
        "href": f"https://data.example/{key}.tif"
    }
    del found["raster:bands"]
    return found


def mounted(tmp_path: Path, remote: Files, assets: dict[str, Doc]) -> Mount:
    mount = using(make(tmp_path, remote=remote), Geo(assets))
    cdse = mount.sources["cdse"]
    cdse = replace(cdse, spec=replace(cdse.spec, bands=TABLE))
    return replace(mount, sources=dict(mount.sources) | {"cdse": cdse})


def rgb() -> dict[str, Doc]:
    return {k: untyped(k) for k in COLORS}


def test_without_the_table_there_is_no_true_color(tmp_path: Path) -> None:
    mount = using(make(tmp_path), Geo(rgb()))
    assert not ls(mount, f"{BASE}/vrt")


def test_the_table_lists_true_color_without_a_request(tmp_path: Path) -> None:
    remote = Files({f"{k}.tif": tiff() for k in COLORS})
    mount = mounted(tmp_path, remote, rgb())
    assert ls(mount, f"{BASE}/vrt") == ["true_color.vrt"]
    assert build(mount).getattr(f"{BASE}/vrt/true_color.vrt", None)["st_size"] > 0
    assert not remote.reads


def test_matching_files_open(tmp_path: Path) -> None:
    remote = Files({f"{k}.tif": tiff() for k in COLORS})
    mount = mounted(tmp_path, remote, rgb())
    ops = build(mount)
    fh = ops.open(f"{BASE}/vrt/true_color.vrt", os.O_RDONLY)
    assert ops.read(None, 1 << 16, 0, fh).startswith(b"<VRTDataset")
    assert sorted(remote.reads) == sorted(remote.files)
    assert not logged(mount.log)


def test_a_file_unlike_the_table_fails_at_open_and_says_why(tmp_path: Path) -> None:
    files = {f"{k}.tif": tiff() for k in COLORS} | {"B03.tif": tiff("uint8")}
    mount = mounted(tmp_path, Files(files), rgb())
    ops = build(mount)
    assert errno(lambda: ops.open(f"{BASE}/vrt/true_color.vrt", os.O_RDONLY)) == EIO
    assert "true_color.vrt\tB03: the file holds Byte, not UInt16" in logged(mount.log)
    assert errno(lambda: ops.open(f"{BASE}/vrt/B03.vrt", os.O_RDONLY)) == EIO
    ops.open(f"{BASE}/vrt/B04+B02.vrt", os.O_RDONLY)


def test_a_file_that_is_not_a_tiff_fails_at_open(tmp_path: Path) -> None:
    files = {f"{k}.tif": tiff() for k in COLORS} | {"B02.tif": b"GIF89a" + bytes(64)}
    mount = mounted(tmp_path, Files(files), rgb())
    ops = build(mount)
    assert errno(lambda: ops.open(f"{BASE}/vrt/B02.vrt", os.O_RDONLY)) == EIO
    assert "B02.vrt\tB02: not a TIFF file" in logged(mount.log)


def test_catalog_types_are_not_checked(tmp_path: Path) -> None:
    typed = band(size=10_000) | {"href": "https://data.example/B05.tif"}
    remote = Files({})
    ops = build(mounted(tmp_path, remote, rgb() | {"B05": typed}))
    ops.open(f"{BASE}/vrt/B05.vrt", os.O_RDONLY)
    assert not remote.reads
