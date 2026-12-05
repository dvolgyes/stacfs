"""The FUSE binding: library choice and readdirplus (§10, §11)."""

import ctypes
import stat
from collections.abc import Iterator, Sequence
from ctypes.util import find_library
from dataclasses import dataclass, field

import pytest

from stacfs._vendor import mfusepy

PLUS = 2
FULL = {
    "st_mode": stat.S_IFREG | 0o444,
    "st_ino": 2000,
    "st_nlink": 1,
    "st_size": 7,
    "st_uid": 11,
    "st_gid": 12,
    "st_mtime": 5_000_000_123,
}
DIR = {"st_mode": stat.S_IFDIR | 0o555, "st_ino": 3000}

type Stat = ctypes._Pointer[ctypes.Structure]


class Info(ctypes.Structure):
    """The part of ``fuse_file_info`` that readdir reads."""

    _fields_ = (("fh", ctypes.c_uint64),)


needs3 = pytest.mark.skipif(
    mfusepy.fuse_version_major != 3, reason="readdirplus needs libfuse 3"
)


@dataclass
class Filler:
    """Records what libfuse would receive; refuses entries past ``room``."""

    room: int = 100
    seen: list[tuple[str, dict[str, int], int]] = field(default_factory=list)

    def __call__(self, buf: object, name: bytes, st: Stat, off: int, flags: int) -> int:
        del buf, off
        if len(self.seen) >= self.room:
            return 1
        self.seen.append((name.decode("utf-8", "surrogateescape"), _fields(st), flags))
        return 0


def _fields(st: Stat) -> dict[str, int]:
    if not st:
        return {}
    got = st.contents
    spec = got.st_mtimespec
    keys = ("st_mode", "st_ino", "st_nlink", "st_size", "st_uid", "st_gid")
    return {k: getattr(got, k) for k in keys} | {
        "st_mtime": spec.tv_sec * 10**9 + spec.tv_nsec
    }


class Ops:
    """A directory with fixed entries."""

    use_ns = True

    def __init__(self, entries: Sequence[object], *, plus: bool) -> None:
        """Serve ``entries``; ``plus`` opts in to readdirplus."""
        self.entries = entries
        self.pulled = 0
        self.use_readdir_plus = plus

    def readdir(self, path: str, fh: int) -> Iterator[object]:
        """Yield the entries, counting how many were taken."""
        del path, fh
        for entry in self.entries:
            self.pulled += 1
            yield entry


def listed(
    ops: Ops, filler: Filler, *, version: tuple[int, int, int] = (3, 18, 2)
) -> Filler:
    """Run the readdir callback of an unmounted binding over ``ops``."""
    fuse = object.__new__(mfusepy.FUSE)
    fuse.operations = ops
    fuse.encoding, fuse.errors, fuse.use_ns = "utf-8", "surrogateescape", True
    fuse.readdir_plus = ops.use_readdir_plus and mfusepy.supports_readdir_plus(version)
    fip = ctypes.pointer(Info())
    assert (
        fuse.readdir_fuse_3(b"/d", None, mfusepy.fuse_fill_dir_t(filler), 0, fip, 0)
        == 0
    )
    return filler


def zeros(attrs: dict[str, int]) -> dict[str, int]:
    """Expect ``attrs`` and zero in every other recorded field."""
    return dict.fromkeys(FULL, 0) | attrs


@pytest.mark.skipif(not find_library("fuse3"), reason="no libfuse 3")
def test_libfuse3_wins_when_installed() -> None:
    assert mfusepy.fuse_version_major == 3


@needs3
def test_full_attributes_go_out_as_plus() -> None:
    seen = listed(Ops([("f", FULL, 0)], plus=True), Filler()).seen
    assert seen == [("f", FULL, PLUS)]


@needs3
def test_mode_and_inode_only_is_not_plus() -> None:
    seen = listed(Ops([("d", DIR, 0)], plus=True), Filler()).seen
    assert seen == [("d", zeros(DIR), 0)]


@needs3
def test_no_plus_without_opt_in() -> None:
    seen = listed(Ops([("f", FULL, 0)], plus=False), Filler()).seen
    assert seen == [("f", zeros({k: FULL[k] for k in ("st_mode", "st_ino")}), 0)]


@needs3
def test_fields_do_not_leak_into_the_next_entry() -> None:
    entries = [("f", FULL, 0), ("d", DIR, 0), ("n", stat.S_IFREG, 0), "s"]
    seen = listed(Ops(entries, plus=True), Filler()).seen
    assert [s[1] for s in seen[1:]] == [
        zeros(DIR),
        zeros({"st_mode": stat.S_IFREG}),
        zeros({}),
    ]


@needs3
def test_full_buffer_stops_the_listing() -> None:
    ops = Ops([(str(i), FULL, 0) for i in range(5)], plus=True)
    seen = listed(ops, Filler(room=2)).seen
    assert ([s[0] for s in seen], ops.pulled) == (["0", "1"], 3)


@needs3
def test_undecodable_names_round_trip() -> None:
    name = b"a\xff".decode("utf-8", "surrogateescape")
    seen = listed(Ops([(name, FULL, 0)], plus=True), Filler()).seen
    assert seen[0][0] == name


@needs3
def test_old_libfuse_never_gets_plus() -> None:
    seen = listed(Ops([("f", FULL, 0)], plus=True), Filler(), version=(3, 17, 0)).seen
    assert seen[0][2] == 0


@pytest.mark.parametrize(
    ("version", "supported"),
    [
        ((2, 9, 9), False),
        ((3, 16, 2), False),
        ((3, 17, 0), False),
        ((3, 17, 1), True),
        ((3, 18, 2), True),
        ((4, 0, 0), True),
    ],
)
def test_readdirplus_needs_libfuse_3_17_1(
    version: tuple[int, int, int], supported: bool
) -> None:
    assert mfusepy.supports_readdir_plus(version) is supported
