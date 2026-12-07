"""Tag values of an image directory of a TIFF or BigTIFF file (§8.4, §8.5)."""

import struct
from types import MappingProxyType

from stacfs.invalid import Invalid

WIDTH, HEIGHT, BITS, SAMPLES, FORMAT, NODATA = 256, 257, 258, 277, 339, 42113
TAGS = frozenset({WIDTH, HEIGHT, BITS, SAMPLES, FORMAT, NODATA})
CODES = MappingProxyType({1: "B", 2: "s", 3: "H", 4: "I", 16: "Q"})
CUT = Invalid("the TIFF header is not within the bytes read")

type Value = tuple[int, ...] | bytes


def directory(
    data: bytes, *, tags: frozenset[int] = TAGS, index: int = 0
) -> dict[int, Value] | Invalid:
    """Return the values of ``tags`` in the image directory number ``index``.

    Every offset and count is checked against ``data`` before it is used,
    so any input gives a result: a value outside ``data`` gives ``CUT``.
    Integer tags give tuples, ASCII tags give bytes.

    Args:
        data: The first bytes of the file.
        tags: The tags to read.
        index: The image directory, from 0, in the order of the file's chain.

    Returns:
        Tag to value, or why the bytes are not a readable TIFF header or
        hold no such image directory.
    """
    start = _start(data, index)
    if isinstance(start, Invalid):
        return start
    order, big, offset = start
    count_code, size = ("Q", 20) if big else ("H", 12)
    first = offset + struct.calcsize(order + count_code)
    if first > len(data):
        return CUT
    (count,) = struct.unpack_from(order + count_code, data, offset)
    if first + count * size > len(data):
        return CUT
    found: dict[int, Value] = {}
    for at in range(count):
        entry = _entry(data, (order, big), first + at * size, tags)
        if isinstance(entry, Invalid):
            return entry
        if entry is not None:
            found[entry[0]] = entry[1]
    return found


def _start(data: bytes, index: int) -> tuple[str, bool, int] | Invalid:
    order = {b"II": "<", b"MM": ">"}.get(data[:2])
    if order is None or len(data) < 8:
        return Invalid("not a TIFF file")
    magic, width, zero = struct.unpack_from(order + "HHH", data, 2)
    if magic == 42:
        big, offset = False, struct.unpack_from(order + "I", data, 4)[0]
    elif magic == 43 and width == 8 and zero == 0 and len(data) >= 16:
        big, offset = True, struct.unpack_from(order + "Q", data, 8)[0]
    else:
        return Invalid("not a TIFF file")
    count, size, link = ("Q", 20, "Q") if big else ("H", 12, "I")
    for _ in range(index):
        if offset + struct.calcsize(order + count) > len(data):
            return CUT
        (entries,) = struct.unpack_from(order + count, data, offset)
        after = offset + struct.calcsize(order + count) + entries * size
        if after + struct.calcsize(order + link) > len(data):
            return CUT
        (offset,) = struct.unpack_from(order + link, data, after)
        if offset == 0:
            return Invalid("no such image directory")
    return order, big, offset


def _entry(
    data: bytes, form: tuple[str, bool], at: int, tags: frozenset[int]
) -> tuple[int, Value] | Invalid | None:
    order, big = form
    head = order + ("HHQ" if big else "HHI")
    tag, kind, count = struct.unpack_from(head, data, at)
    if tag not in tags:
        return None
    code = CODES.get(kind)
    if code is None:
        return Invalid(f"TIFF tag {tag} has an unsupported type")
    total = struct.calcsize(code) * count
    where = at + struct.calcsize(head)
    if total > (8 if big else 4):
        where = struct.unpack_from(order + ("Q" if big else "I"), data, where)[0]
    if where + total > len(data):
        return CUT
    if code == "s":
        return tag, data[where : where + total]
    return tag, struct.unpack_from(f"{order}{count}{code}", data, where)
