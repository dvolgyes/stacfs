"""Member attributes from the central directory, and their layout (§8.7, D34)."""

from dataclasses import replace

import pytest

from stacfs.invalid import Invalid
from stacfs.net.window import Window
from stacfs.zips.arrange import arrange
from stacfs.zips.central import central
from stacfs.zips.contents import Contents
from tests.zips.packed import DEFLATED, STORED, Ranges, pack

SAFE = "S.SAFE"
ZIP = pack(
    (f"{SAFE}/manifest.safe", b"m" * 100, DEFLATED),
    ("../evil", b"x", STORED),
    (f"{SAFE}/GRANULE/B04.jp2", b"\x00\x01" * 50, STORED),
    (f"{SAFE}/", b"", STORED),
    ("a//b", b"x", STORED),
    (".hidden", b"x", STORED),
    (f"{SAFE}/GRANULE", b"clash", STORED),
    ("top.txt", b"t", DEFLATED),
)


def contents(data: bytes = ZIP, **kw: int) -> Contents:
    found = central(Ranges(data), len(data), **kw)
    assert isinstance(found, Contents)
    return found


def test_members_carry_their_central_directory_attributes() -> None:
    first = contents().members[0]
    assert (first.index, first.name, first.size, first.data.method) == (
        0,
        f"{SAFE}/manifest.safe",
        100,
        DEFLATED,
    )
    assert first.offset == 0
    assert first.data.packed < first.size
    assert first.raw == first.name.encode()


def test_a_small_zip_needs_one_request() -> None:
    ranges = Ranges(ZIP)
    assert isinstance(central(ranges, len(ZIP)), Contents)
    assert [(w.start, w.stop) for w in ranges.asked] == [(0, len(ZIP))]


def test_a_central_directory_before_the_tail_takes_one_more_request() -> None:
    ranges = Ranges(ZIP)
    found = central(ranges, len(ZIP), tail=64)
    assert isinstance(found, Contents)
    assert len(found.members) == 8
    assert len(ranges.asked) == 2
    assert ranges.asked[1].stop == ranges.asked[0].start


@pytest.mark.parametrize(
    ("data", "kw"),
    [
        (b"", {}),
        (b"not a zip" * 10, {}),
        (ZIP[:-30], {}),
        (ZIP, {"tail": 64, "most": 64}),
    ],
)
def test_unreadable_central_directories_are_invalid(
    data: bytes, kw: dict[str, int]
) -> None:
    assert isinstance(central(Ranges(data), len(data), **kw), Invalid)


def test_a_short_second_read_is_invalid() -> None:
    ranges = Ranges(ZIP)

    def short(window: Window) -> bytes:
        return ranges(window)[: -1 if ranges.asked[1:] else None]

    assert isinstance(central(short, len(ZIP), tail=64), Invalid)
    assert len(ranges.asked) == 2


def test_layout_keeps_zip_order_and_hides_bad_paths() -> None:
    shape = arrange(contents())
    assert shape.dirs[()] == (SAFE, "top.txt")
    assert shape.dirs[(SAFE,)] == ("manifest.safe", "GRANULE")
    assert shape.dirs[(SAFE, "GRANULE")] == ("B04.jp2",)
    assert shape.files[(SAFE, "GRANULE", "B04.jp2")].size == 100
    assert shape.hidden == 4


def test_a_member_beyond_the_central_directory_is_hidden() -> None:
    found = contents()
    moved = replace(found.members[-1], offset=found.end)
    moved = Contents((*found.members[:-1], moved), found.end)
    assert "top.txt" not in arrange(moved).dirs[()]
