"""Extraction of members from a stream of zip bytes (§8.7, D34)."""

import io
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field, replace

import pytest

from stacfs.invalid import Invalid
from stacfs.zips.central import central
from stacfs.zips.contents import Contents
from stacfs.zips.member import Member
from stacfs.zips.unpacker import Unpacker
from tests.zips.packed import DEFLATED, STORED, Ranges, pack

TEXT = b"stacfs " * 3000
NOISE = bytes(range(256)) * 40
ZIP = pack(("a.txt", TEXT, DEFLATED), ("b.bin", NOISE, STORED), ("c.txt", b"", STORED))


def members(data: bytes = ZIP) -> tuple[Member, ...]:
    found = central(Ranges(data), len(data))
    assert isinstance(found, Contents)
    return found.members


@dataclass
class Plan:
    """Extracts ``wanted`` members in zip order and records the outcomes."""

    wanted: list[Member]
    room: bool = True
    stop: Member | None = None
    outs: dict[str, io.BytesIO] = field(default_factory=dict)
    ended: dict[str, Invalid | None] = field(default_factory=dict)
    dropped: list[str] = field(default_factory=list)

    def next(self, pos: int) -> Member | None:
        return next((m for m in self.wanted if m.offset >= pos), None)

    def keep(self, member: Member, pos: int) -> bool:
        del pos
        return member != self.stop

    def begin(self, member: Member) -> io.BytesIO | None:
        self.outs[member.name] = io.BytesIO()
        return self.outs[member.name] if self.room else None

    def finish(self, member: Member, failure: Invalid | None) -> None:
        self.ended[member.name] = failure
        self.wanted.remove(member)

    def abandon(self, member: Member) -> None:
        self.dropped.append(member.name)


def run(plan: Plan, data: bytes = ZIP, start: int = 0, size: int = 1000) -> int:
    sink = Unpacker(plan, start)
    taken = 0
    for at in range(start, len(data), size):
        chunk = data[at : at + size]
        got = sink.write(chunk)
        taken += got
        if got < len(chunk):
            break
    sink.close()
    return taken


@pytest.mark.parametrize("size", [1, 7, 1000, len(ZIP)])
def test_members_are_extracted_in_any_chunking(size: int) -> None:
    plan = Plan(list(members()))
    run(plan, size=size)
    assert plan.ended == {"a.txt": None, "b.bin": None, "c.txt": None}
    assert plan.outs["a.txt"].getvalue() == TEXT
    assert plan.outs["b.bin"].getvalue() == NOISE


def test_the_stream_ends_when_nothing_is_left() -> None:
    a, b, _ = members()
    plan = Plan([b])
    taken = run(plan, start=a.offset)
    assert list(plan.ended) == ["b.bin"]
    assert taken == members()[2].offset


def test_no_room_ends_the_stream_before_the_member() -> None:
    plan = Plan(list(members()), room=False)
    assert run(plan) == 0
    assert not plan.ended


def test_a_stopped_member_is_abandoned() -> None:
    a, b, c = members()
    plan = Plan([a, b, c], stop=b)
    run(plan, size=100)
    assert plan.ended == {"a.txt": None}
    assert plan.dropped == ["b.bin"]


def test_a_cut_stream_abandons_the_partial_member() -> None:
    a, *_ = members()
    plan = Plan([a])
    run(plan, ZIP[: a.offset + 50])
    assert plan.dropped == ["a.txt"]


def coded(member: Member, **change: int) -> Member:
    return replace(member, data=replace(member.data, **change))


@pytest.mark.parametrize(
    ("change", "why"),
    [
        (lambda m: coded(m, crc=1), "CRC-32"),
        (lambda m: coded(m, size=len(TEXT) - 1), "larger"),
        (lambda m: coded(m, size=len(TEXT) + 1), "size differs"),
        (lambda m: coded(m, method=STORED), "local header"),
        (lambda m: replace(m, name="x.txt"), "local header"),
        (lambda m: replace(m, flags=1), "encrypted"),
    ],
)
def test_a_member_that_fails_a_check_fails(
    change: Callable[[Member], Member], why: str
) -> None:
    plan = Plan([change(members()[0])])
    run(plan)
    (failure,) = plan.ended.values()
    assert isinstance(failure, Invalid)
    assert why in failure.reason


def test_a_stored_member_must_keep_its_size() -> None:
    b = members()[1]
    plan = Plan([coded(b, packed=b.size - 1)])
    run(plan)
    (failure,) = plan.ended.values()
    assert isinstance(failure, Invalid)
    assert "stored with a compressed size" in failure.reason


def test_an_unknown_method_fails() -> None:
    data = bytearray(ZIP)
    a = members()[0]
    data[a.offset + 8 : a.offset + 10] = (12).to_bytes(2, "little")
    plan = Plan([coded(a, method=12)])
    run(plan, bytes(data))
    (failure,) = plan.ended.values()
    assert isinstance(failure, Invalid)
    assert "unknown compression" in failure.reason


def test_corrupt_deflate_data_fails() -> None:
    data = bytearray(ZIP)
    a = members()[0]
    data[a.offset + 30 + 5 : a.offset + 30 + 25] = b"\xff" * 20
    plan = Plan([a])
    run(plan, bytes(data))
    assert isinstance(plan.ended["a.txt"], Invalid)


def test_output_never_exceeds_the_declared_size() -> None:
    bomb = b"\x00" * 1_000_000
    data = pack(("z", bomb, DEFLATED))
    (z,) = members(data)
    plan = Plan([coded(z, size=10)])
    run(plan, data)
    assert len(plan.outs["z"].getvalue()) <= 10
    assert isinstance(plan.ended["z"], Invalid)


def test_a_failed_header_skips_to_the_next_member() -> None:
    a, b, _ = members()
    plan = Plan([replace(a, name="other"), b])
    run(plan)
    assert isinstance(plan.ended["other"], Invalid)
    assert plan.ended["b.bin"] is None


def test_raw_deflate_matches_zlib() -> None:
    plan = Plan(list(members()))
    run(plan)
    assert zlib.crc32(plan.outs["a.txt"].getvalue()) == members()[0].data.crc
