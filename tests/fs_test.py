"""FUSE callbacks called directly: attributes, listings, reads, refusals (§10, §11, §12)."""

import os
import stat as st
from collections.abc import Callable
from dataclasses import replace
from errno import EACCES, EBADF, EINVAL, EIO, EISDIR, ENOENT, ENOTDIR, EROFS
from pathlib import Path

import pytest

from stacfs._vendor.mfusepy import FuseOSError
from stacfs.backends.cursor import Cursor
from stacfs.backends.page import Page
from stacfs.data.blocks import BLOCK
from stacfs.fs.ino import FLOOR, ino
from stacfs.fs.stacfs import Stacfs
from stacfs.invalid import Invalid
from stacfs.net.measure import Measure
from stacfs.net.reach import Reach
from stacfs.net.sink import Sink
from stacfs.net.window import Window
from stacfs.nodes.mount import Mount
from stacfs.query.model import Query
from tests.fakes import DATA, Backend, Refusing, Remote, logged, make, using

ITEM = "/cdse/a%2Fb/S2A_1"
TIF = f"{ITEM}/B04.tif"
MTIME = 1_700_000_000_000_000_000


@pytest.fixture
def ops(tmp_path: Path) -> Stacfs:
    return build(make(tmp_path))


def build(mount: Mount, closed: list[str] | None = None) -> Stacfs:
    done = [] if closed is None else closed
    return Stacfs(
        mount,
        owner=(1000, 100),
        mtime=MTIME,
        close=lambda: done.append("x"),
        invalidate=lambda _: None,
    )


def errno(call: object) -> int:
    assert callable(call)
    with pytest.raises(FuseOSError) as caught:
        call()
    assert caught.value.errno is not None
    return caught.value.errno


def names(ops: Stacfs, path: str) -> list[str]:
    return [name for name, _, _ in ops.readdir(path, 0)]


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
    assert tif["st_blksize"] == 256 * 1024
    guide = ops.getattr("/llms.txt", None)
    assert guide["st_mode"] == st.S_IFREG | 0o444
    assert guide["st_size"] == len(b"# guide\n")


def test_inodes_are_stable_and_above_the_floor(ops: Stacfs) -> None:
    assert ops.getattr(TIF, None)["st_ino"] == ino(TIF)
    assert ops.getattr(TIF + "/", None)["st_ino"] == ino(TIF)
    assert ino(TIF) != ino(ITEM)
    assert all(ino(f"/{n}") >= FLOOR for n in range(2000))
    assert all(ino(f"/{n}") < 1 << 63 for n in range(2000))


def test_listing_is_buffered(ops: Stacfs) -> None:
    entries = ops.readdir("/", 0)
    assert [name for name, _, _ in entries] == [
        ".",
        "..",
        ".stac",
        "llms.txt",
        "cdse",
        "nbs",
    ]
    assert {offset for _, _, offset in entries} == {0}
    assert entries[0][1] == {"st_mode": st.S_IFDIR, "st_ino": ino("/")}
    assert entries[4][1]["st_ino"] == ino("/cdse")
    assert "B04.tif" in names(ops, ITEM)


def test_known_entries_carry_the_attributes_of_getattr(ops: Stacfs) -> None:
    entries = ops.readdir("/", 0)[2:]
    assert all("st_nlink" in attrs for _, attrs, _ in entries)
    assert all(attrs == ops.getattr(f"/{n}", None) for n, attrs, _ in entries)


def test_registered_children_are_looked_up(ops: Stacfs) -> None:
    ops.mkdir("/?q=mine", 0o755)
    attrs = {n: a for n, a, _ in ops.readdir("/", 0)}["?q=mine"]
    assert attrs == {"st_ino": ino("/?q=mine"), "st_mode": st.S_IFDIR}


def test_reads(ops: Stacfs) -> None:
    assert read(ops, TIF, 100, 70_000) == DATA[70_000:70_100]
    assert read(ops, TIF, 100, len(DATA) - 10) == DATA[-10:]
    assert read(ops, TIF, 100, len(DATA) + 5) == b""
    assert read(ops, "/llms.txt", 5, 2) == b"guide"
    assert read(ops, f"{ITEM}/properties/eo:cloud_cover", 64, 0) == b"12.4\n"


def test_a_data_file_reads_through_the_reader_of_its_provider_category(
    tmp_path: Path,
) -> None:
    mount = make(tmp_path)
    cdse = mount.sources["cdse"]
    local = replace(cdse, spec=replace(cdse.spec, reach=Reach.LOOPBACK))
    ops = build(
        replace(
            mount,
            sources={**mount.sources, "cdse": local},
            readers={Reach.LOOPBACK: mount.readers[Reach.PUBLIC]},
        )
    )
    assert read(ops, TIF, 100, 70_000) == DATA[70_000:70_100]


class Long(Remote):
    """Serves sixteen blocks; records background windows."""

    data = bytes(16 * BLOCK)
    ahead: list[Window]

    def __init__(self) -> None:
        self.ahead = []

    def read(self, url: str, window: Window) -> bytes | None:
        return self.data[window.start : window.stop]

    def size(self, url: str) -> Measure:
        return Measure(len(self.data))

    def download(
        self,
        url: str,
        sink: Sink,
        limit: int,
        *,
        window: Window | None = None,
        background: bool = False,
    ) -> int:
        assert window is not None
        assert background
        self.ahead.append(window)
        return sink(self.data[window.start : window.stop])


def test_sequential_reads_of_one_handle_fetch_the_next_block(tmp_path: Path) -> None:
    remote = Long()
    ops = build(make(tmp_path, remote=remote, run=lambda job: job()))
    fh = ops.open(f"{ITEM}/B08.jp2", os.O_RDONLY)
    for block in (0, 1, 2):
        ops.read(None, 4096, (block + 1) * BLOCK - 4096, fh)
    ops.release(None, fh)
    assert remote.ahead == [Window(3 * BLOCK, 4 * BLOCK)]


def read_eight_blocks(ops: Stacfs, fh: int) -> None:
    for block in range(8):
        ops.read(None, 4096, (block + 1) * BLOCK - 4096, fh)


def test_an_open_file_fetches_a_long_window(tmp_path: Path) -> None:
    remote = Long()
    ops = build(make(tmp_path, remote=remote, run=lambda job: job(), cache=64 * BLOCK))
    fh = ops.open(f"{ITEM}/B08.jp2", os.O_RDONLY)
    read_eight_blocks(ops, fh)
    assert remote.ahead[-1] == Window(8 * BLOCK, 16 * BLOCK)


def test_a_closed_file_drops_its_long_window(tmp_path: Path) -> None:
    remote = Long()
    jobs: list[Callable[[], None]] = []
    ops = build(make(tmp_path, remote=remote, run=jobs.append, cache=64 * BLOCK))
    fh = ops.open(f"{ITEM}/B08.jp2", os.O_RDONLY)
    read_eight_blocks(ops, fh)
    ops.release(None, fh)
    for job in jobs:
        job()
    assert Window(8 * BLOCK, 16 * BLOCK) not in remote.ahead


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
        (lambda o: o.readdir(TIF, 0), ENOTDIR),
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
    ("name", "args"),
    [
        *[
            (name, (TIF, 0))
            for name in (
                "chmod",
                "chown",
                "rename",
                "link",
                "symlink",
                "mknod",
                "setxattr",
                "removexattr",
                "mkdir",
                "truncate",
            )
        ],
        ("create", (TIF, 0o644, os.O_WRONLY)),
        ("utimens", (TIF, None)),
        ("open", (TIF, os.O_WRONLY)),
        ("rmdir", (TIF,)),
        ("unlink", (TIF,)),
        ("mkdir", ("/cdse/plain", 0o755)),
    ],
)
def test_mutations_outside_the_query_surface_are_refused(
    ops: Stacfs, name: str, args: tuple[object, ...]
) -> None:
    assert errno(lambda: getattr(ops, name)(*args)) == EROFS


def test_unexpected_failure_is_logged_eio(tmp_path: Path) -> None:
    class Broken(Backend):
        def search(self, query: Query, cursor: Cursor | None) -> Page | Invalid:
            raise ZeroDivisionError

    mount = using(make(tmp_path), Broken())
    ops = build(mount)
    assert errno(lambda: ops.readdir("/cdse/a%2Fb", 0)) == EIO
    log = logged(mount.log)
    assert "/cdse/a%2Fb\tinternal error: ZeroDivisionError" in log
    assert errno(lambda: ops.getattr("/cdse/a%2Fb/nope", None)) == ENOENT
    assert log == logged(mount.log)


def test_statfs_and_destroy(tmp_path: Path) -> None:
    closed: list[str] = []
    ops = build(make(tmp_path), closed)
    assert ops.statfs("/")["f_bsize"] == 256 * 1024
    assert ops.statfs("/")["f_frsize"] == 4096
    ops.destroy("/")
    assert closed == ["x"]


def test_domain_failure_is_logged_with_its_reason(tmp_path: Path) -> None:
    mount = using(make(tmp_path), Refusing())
    assert errno(lambda: build(mount).readdir("/cdse/a%2Fb", 0)) == EIO
    assert "/cdse/a%2Fb\tno search here" in logged(mount.log)
