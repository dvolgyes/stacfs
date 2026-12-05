"""FUSE callbacks called directly: attributes, listings, reads, refusals (§10, §11, §12)."""

import os
import stat as st
from errno import EACCES, EBADF, EINVAL, EIO, EISDIR, ENOENT, ENOTDIR, EROFS
from pathlib import Path

import pytest
from mfusepy import FuseOSError

from stacfs.backends.cursor import Cursor
from stacfs.backends.page import Page
from stacfs.fs.ino import FLOOR, ino
from stacfs.fs.stacfs import Stacfs
from stacfs.invalid import Invalid
from stacfs.nodes.mount import Mount
from stacfs.nodes.source import Source
from stacfs.query.model import Query
from tests.nodes_test import DATA, Backend, make

ITEM = "/cdse/a%2Fb/S2A_1"
TIF = f"{ITEM}/B04.tif"
MTIME = 1_700_000_000_000_000_000


@pytest.fixture
def ops(tmp_path: Path) -> Stacfs:
    return build(make(tmp_path, zips=False))


def build(mount: Mount, closed: list[str] | None = None) -> Stacfs:
    done = [] if closed is None else closed
    return Stacfs(mount, owner=(1000, 100), mtime=MTIME, close=lambda: done.append("x"))


def errno(call: object) -> int:
    assert callable(call)
    with pytest.raises(FuseOSError) as caught:
        call()
    assert caught.value.errno is not None
    return caught.value.errno


def names(ops: Stacfs, path: str) -> list[str]:
    return [name for name, _, _ in ops.readdir_with_offset(path, 0, 0)]


def read(ops: Stacfs, path: str, size: int, offset: int) -> bytes:
    fh = ops.open(path, os.O_RDONLY)
    try:
        return ops.read(None, size, offset, fh)
    finally:
        ops.release(None, fh)


def test_modes_and_sizes(ops: Stacfs) -> None:
    root = ops.getattr("/", None)
    assert root["st_mode"] == st.S_IFDIR | 0o755
    assert ops.getattr("/.stac", None)["st_mode"] == st.S_IFDIR | 0o555
    assert ops.getattr(f"{ITEM}/assets", None)["st_mode"] == st.S_IFDIR | 0o555
    tif = ops.getattr(TIF, None)
    assert tif["st_mode"] == st.S_IFREG | 0o444
    assert tif["st_size"] == len(DATA)
    assert tif["st_uid"] == 1000
    assert tif["st_gid"] == 100
    assert tif["st_mtime"] == MTIME
    help_md = ops.getattr("/.stac/help.md", None)
    assert help_md["st_size"] == len(b"help\n")


def test_inodes_are_stable_and_above_the_floor(ops: Stacfs) -> None:
    assert ops.getattr(TIF, None)["st_ino"] == ino(TIF)
    assert ops.getattr(TIF + "/", None)["st_ino"] == ino(TIF)
    assert ino(TIF) != ino(ITEM)
    assert all(ino(f"/{n}") >= FLOOR for n in range(2000))
    assert all(ino(f"/{n}") < 1 << 63 for n in range(2000))


def test_listing_with_offsets(ops: Stacfs) -> None:
    entries = ops.readdir_with_offset("/", 0, 0)
    assert [name for name, _, _ in entries] == [".", "..", ".stac", "cdse", "nbs"]
    assert [offset for _, _, offset in entries] == [1, 2, 3, 4, 5]
    assert entries[3][1]["st_ino"] == ino("/cdse")
    assert ops.readdir_with_offset("/", 3, 0) == entries[3:]
    assert not ops.readdir_with_offset("/", 5, 0)
    assert "B04.tif" in names(ops, ITEM)


def test_reads(ops: Stacfs) -> None:
    assert read(ops, TIF, 100, 70_000) == DATA[70_000:70_100]
    assert read(ops, TIF, 100, len(DATA) - 10) == DATA[-10:]
    assert read(ops, TIF, 100, len(DATA) + 5) == b""
    assert read(ops, "/.stac/help.md", 3, 1) == b"elp"
    assert read(ops, f"{ITEM}/properties/eo:cloud_cover", 64, 0) == b"12.4\n"


def test_getattr_by_handle(ops: Stacfs) -> None:
    fh = ops.open(TIF, os.O_RDONLY)
    assert ops.getattr(None, fh)["st_size"] == len(DATA)
    ops.release(None, fh)
    assert errno(lambda: ops.getattr(None, fh)) == EBADF
    assert errno(lambda: ops.read(None, 1, 0, fh)) == EBADF


@pytest.mark.parametrize(
    ("call", "code"),
    [
        (lambda o: o.getattr("/nope", None), ENOENT),
        (lambda o: o.getattr(f"{ITEM}/nope", None), ENOENT),
        (lambda o: o.readdir_with_offset(TIF, 0, 0), ENOTDIR),
        (lambda o: o.open(ITEM, os.O_RDONLY), EISDIR),
        (lambda o: o.open(TIF, os.O_WRONLY), EROFS),
        (lambda o: o.open(TIF, os.O_RDWR), EROFS),
        (lambda o: o.readlink(TIF), EINVAL),
        (lambda o: o.access(TIF, os.W_OK), EACCES),
        (lambda o: o.access(TIF, os.X_OK), EACCES),
        (lambda o: o.access("/.stac", os.W_OK), EACCES),
        (lambda o: o.access("/nope", os.F_OK), ENOENT),
    ],
)
def test_errors(ops: Stacfs, call: object, code: int) -> None:
    assert callable(call)
    assert errno(lambda: call(ops)) == code


def test_access(ops: Stacfs) -> None:
    assert ops.access(TIF, os.R_OK) == 0
    assert ops.access(ITEM, os.R_OK | os.X_OK) == 0
    assert ops.access("/", os.W_OK) == 0
    assert ops.access("/cdse/a%2Fb", os.W_OK) == 0


@pytest.mark.parametrize(
    "name",
    [
        "chmod",
        "chown",
        "rename",
        "link",
        "symlink",
        "mknod",
        "setxattr",
        "removexattr",
        "mkdir",
        "rmdir",
        "create",
        "truncate",
        "write",
        "unlink",
        "utimens",
    ],
)
def test_mutations_are_refused(ops: Stacfs, name: str) -> None:
    assert errno(lambda: getattr(ops, name)(TIF, 0)) == EROFS


def test_unexpected_failure_is_logged_eio(tmp_path: Path) -> None:
    class Broken(Backend):
        def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
            raise ZeroDivisionError

    mount = make(tmp_path, zips=False)
    spec = mount.sources["cdse"].spec
    mount = Mount(
        {"cdse": Source(spec, Broken())},
        mount.names,
        mount.reader,
        mount.meta,
        mount.log,
    )
    ops = build(mount)
    assert errno(lambda: ops.readdir_with_offset("/cdse/a%2Fb", 0, 0)) == EIO
    log = mount.log.text()
    assert "/cdse/a%2Fb\tinternal error: ZeroDivisionError" in log
    assert errno(lambda: ops.getattr("/cdse/a%2Fb/nope", None)) == ENOENT
    assert log == mount.log.text()


def test_statfs_and_destroy(tmp_path: Path) -> None:
    closed: list[str] = []
    ops = build(make(tmp_path, zips=False), closed)
    assert ops.statfs("/")["f_bsize"] == 4096
    ops.destroy("/")
    assert closed == ["x"]


def test_domain_failure_is_logged_with_its_reason(tmp_path: Path) -> None:
    class Refusing(Backend):
        def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
            return Invalid("no search here")

    mount = make(tmp_path, zips=False)
    spec = mount.sources["cdse"].spec
    mount = Mount(
        {"cdse": Source(spec, Refusing())},
        mount.names,
        mount.reader,
        mount.meta,
        mount.log,
    )
    assert errno(lambda: build(mount).readdir_with_offset("/cdse/a%2Fb", 0, 0)) == EIO
    assert "collection a/b: no search here" in mount.log.text()
