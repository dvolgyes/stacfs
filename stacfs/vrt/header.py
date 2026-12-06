"""The layout of the first image of a TIFF file, from its header bytes (§8.5)."""

from types import MappingProxyType

from stacfs.invalid import Invalid
from stacfs.vrt.layout import Layout
from stacfs.vrt.tiff import (
    BITS,
    FORMAT,
    HEIGHT,
    NODATA,
    SAMPLES,
    WIDTH,
    Value,
    directory,
)

TYPES = MappingProxyType(
    {
        (1, 8): "Byte",
        (2, 8): "Int8",
        (1, 16): "UInt16",
        (2, 16): "Int16",
        (1, 32): "UInt32",
        (2, 32): "Int32",
        (1, 64): "UInt64",
        (2, 64): "Int64",
        (3, 32): "Float32",
        (3, 64): "Float64",
        (5, 32): "CInt16",
        (5, 64): "CInt32",
        (6, 64): "CFloat32",
        (6, 128): "CFloat64",
    }
)


def header(data: bytes) -> Layout | Invalid:
    """Return the size, bands, and data type of the first image in ``data``.

    Any bytes give a result. Every band must have the same sample format
    and bit depth, which together give one GDAL data type. Packed integer
    depths, such as the 15 bits of Sentinel-2 bands, widen to the next
    byte width, as in GDAL.

    Args:
        data: The first bytes of the file.

    Returns:
        The layout, or why it cannot be read.
    """
    tags = directory(data)
    if isinstance(tags, Invalid):
        return tags
    width, height = _single(tags.get(WIDTH)), _single(tags.get(HEIGHT))
    count = _single(tags.get(SAMPLES, (1,)))
    if not (width and height and count):
        return Invalid("the TIFF header has no single positive size or band count")
    bits = tags.get(BITS, (1,))
    formats = tags.get(FORMAT, (1,))
    if not (isinstance(bits, tuple) and isinstance(formats, tuple)) or (
        len(set(bits)) != 1 or len(set(formats)) != 1
    ):
        return Invalid("the bands of the TIFF file have different or unknown types")
    dtype = TYPES.get((formats[0], _widened(formats[0], bits[0])))
    if dtype is None:
        return Invalid("the TIFF file has an unsupported data type")
    nodata = tags.get(NODATA)
    text = (
        nodata.split(b"\0")[0].decode("latin-1").strip()
        if isinstance(nodata, bytes)
        else None
    )
    return Layout(width, height, count, dtype, text)


def _widened(form: int, bits: int) -> int:
    if form in {1, 2} and 0 < bits <= 64:
        return next(w for w in (8, 16, 32, 64) if bits <= w)
    return bits


def _single(value: Value | None) -> int:
    return value[0] if isinstance(value, tuple) and len(value) == 1 else 0
