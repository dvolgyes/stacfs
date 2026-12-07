"""The tile map of a tiled TIFF, and reads that fetch whole tiles (§8.4)."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

import numpy as np
import pytest
import rasterio
from hypothesis import given
from hypothesis import strategies as st
from rasterio.transform import Affine

from stacfs.data.blocks import BLOCK, Blocks
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.data.tiles import LARGEST, Tiles
from stacfs.invalid import Invalid
from stacfs.net.measure import Measure
from stacfs.net.sink import Sink
from stacfs.net.window import Window
from stacfs.vrt.tiff import directory

URL = "https://data.example/c.tif"


def cog(**options: str) -> tuple[bytes, set[tuple[int, int]]]:
    """Return a 1024×1024 COG with 256×256 tiles and 2 overviews, and GDAL's
    byte ranges of its full-resolution tiles."""
    profile: dict[str, Any] = {
        "driver": "COG",
        "width": 1024,
        "height": 1024,
        "count": 1,
        "dtype": "uint16",
        "crs": "EPSG:32633",
        "transform": Affine(10, 0, 0, 0, -10, 0),
        "BLOCKSIZE": "256",
        "OVERVIEW_COUNT": "2",
    } | options
    pixels = np.random.default_rng(1).integers(0, 65535, (1, 1024, 1024))
    with TemporaryDirectory() as root:
        path = Path(root) / "c.tif"
        with rasterio.open(path, "w", **profile) as ds:
            ds.write(pixels.astype("uint16"))
        with rasterio.open(path) as ds:
            spans = set()
            for x in range(4):
                for y in range(4):
                    at = int(
                        str(ds.get_tag_item(f"BLOCK_OFFSET_{x}_{y}", "TIFF", bidx=1))
                    )
                    size = int(
                        str(ds.get_tag_item(f"BLOCK_SIZE_{x}_{y}", "TIFF", bidx=1))
                    )
                    spans.add((at, at + size))
        return path.read_bytes(), spans


@pytest.fixture(scope="module")
def made() -> tuple[bytes, set[tuple[int, int]]]:
    return cog()


@pytest.mark.parametrize("big", ["NO", "YES"])
def test_the_map_holds_the_tiles_of_every_image_directory(big: str) -> None:
    data, full = cog(BIGTIFF=big)
    tiles = Tiles.parse(data[:BLOCK])
    spans = set(zip(tiles.starts, tiles.stops, strict=True))
    assert full <= spans
    assert len(spans) == 16 + 4 + 1
    assert list(tiles.starts) == sorted(tiles.starts)


def test_the_second_image_directory_is_the_first_overview(
    made: tuple[bytes, set[tuple[int, int]]],
) -> None:
    head = made[0][:BLOCK]
    found = directory(head, index=1)
    assert not isinstance(found, Invalid)
    assert found[256] == (512,)
    assert "no such" in str(directory(head, index=3))


def test_a_read_maps_to_the_tiles_that_hold_its_ends() -> None:
    tiles = Tiles((100, 200, 300), (190, 300, 400))
    assert tiles.around(Window(120, 130), 1000) == (Window(100, 190), range(1))
    assert tiles.around(Window(250, 350), 1000) == (Window(200, 400), range(1, 3))
    assert tiles.around(Window(250, 350), 380) == (Window(200, 380), range(1, 3))
    assert tiles.around(Window(50, 120), 1000) is None
    assert tiles.around(Window(150, 195), 1000) is None
    assert Tiles((0,), (LARGEST + 1,)).around(Window(5, 6), LARGEST + 1) is None


@pytest.mark.parametrize("head", [b"", b"not a tiff", b"II*\0\x08\0\0\0\0\0\0\0\0\0"])
def test_no_tiled_tiff_gives_no_tiles(head: bytes) -> None:
    assert Tiles.parse(head) == Tiles()


@given(st.binary(min_size=8, max_size=600))
def test_any_head_gives_a_map(rest: bytes) -> None:
    assert isinstance(Tiles.parse(b"II*\0\x08\0\0\0" + rest), Tiles)
    assert isinstance(Tiles.parse(b"II+\0\x08\0\0\0\x10" + bytes(7) + rest), Tiles)


class Store:
    """Answers ranges of ``data`` and records them."""

    data: bytes
    reads: list[Window]

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.reads = []

    def read(self, url: str, window: Window) -> bytes | None:
        self.reads.append(window)
        return self.data[window.start : window.stop]

    def size(self, url: str) -> Measure:
        return Measure(len(self.data), ranged=True)

    def download(
        self,
        url: str,
        sink: Sink,
        limit: int,
        *,
        window: Window | None = None,
        background: bool = False,
    ) -> int:
        raise AssertionError("no download")


def test_a_read_inside_a_tile_fetches_the_whole_tile(
    tmp_path: Path, made: tuple[bytes, set[tuple[int, int]]]
) -> None:
    data, full = made
    store = Store(data)
    spool = Spool(tmp_path, size=1 << 30, largest=len(data))
    read = Reader(store, Blocks.sized(1 << 30), spool, ttl=60)
    start, stop = max(full)
    assert read.read(URL, 0, 16, len(data)) == data[:16]
    assert read.read(URL, start + 10, 100, len(data)) == data[start + 10 : start + 110]
    first, last = start // BLOCK, (stop - 1) // BLOCK
    assert store.reads[1:] == [
        Window(BLOCK * first, min(BLOCK * (last + 1), len(data)))
    ]
    store.reads.clear()
    assert read.read(URL, stop - 50, 50, len(data)) == data[stop - 50 : stop]
    assert not store.reads
