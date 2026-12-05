"""The write callbacks of written-form query directories (§6.3, §10)."""

import json
import os
import stat as st
from errno import EACCES, EBADF, EFBIG, EINVAL, ENOENT, ENOSPC
from pathlib import Path

import pytest

from stacfs._vendor.mfusepy import FuseOSError
from stacfs.fs.draft import LARGEST
from stacfs.fs.stacfs import Stacfs
from stacfs.paths.reserved import RESULT_FILES
from tests.fakes import make

MINE = "/cdse/a%2Fb/?q=mine"
FILE = f"{MINE}/filter.json"


@pytest.fixture
def ops(tmp_path: Path) -> Stacfs:
    found = Stacfs(
        make(tmp_path),
        owner=(1, 1),
        mtime=0,
        close=lambda: None,
        invalidate=lambda _: None,
    )
    found.mkdir(MINE, 0o755)
    return found


def errno(call: object) -> int:
    assert callable(call)
    with pytest.raises(FuseOSError) as caught:
        call()
    assert caught.value.errno is not None
    return caught.value.errno


def names(ops: Stacfs, path: str) -> list[str]:
    return [name for name, _, _ in ops.readdir(path, 0)][2:]


def put(ops: Stacfs, data: bytes, flags: int = os.O_WRONLY | os.O_TRUNC) -> None:
    fh = ops.open(FILE, flags)
    ops.write(FILE, data, 0, fh)
    ops.flush(FILE, fh)
    ops.release(FILE, fh)


def state(ops: Stacfs) -> str:
    return json.loads(content(ops, f"{MINE}/status.json"))["state"]


def content(ops: Stacfs, path: str = FILE) -> bytes:
    fh = ops.open(path, os.O_RDONLY)
    try:
        return ops.read(path, 1 << 16, 0, fh)
    finally:
        ops.release(path, fh)


def test_create_write_release_commits(ops: Stacfs) -> None:
    assert ops.getattr(MINE, None)["st_mode"] == st.S_IFDIR | 0o555
    fh = ops.create(FILE, 0o644, os.O_WRONLY)
    ops.write(FILE, b'{"limit": ', 0, fh)
    ops.write(FILE, b"1}", 10, fh)
    assert ops.getattr(None, fh)["st_size"] == 12
    assert names(ops, MINE) == ["status.json"]
    ops.flush(FILE, fh)
    assert names(ops, MINE)[: len(RESULT_FILES)] == list(RESULT_FILES)
    ops.release(FILE, fh)
    assert ops.getattr(FILE, None)["st_mode"] == st.S_IFREG | 0o644
    assert content(ops) == b'{"limit": 1}'
    assert ops.getattr(MINE, None)["st_mode"] == st.S_IFDIR | 0o755


def test_rewrite_and_append(ops: Stacfs) -> None:
    put(ops, b'{"limit": 1}')
    put(ops, b"{}")
    assert content(ops) == b"{}"
    fh = ops.open(FILE, os.O_WRONLY)
    ops.write(FILE, b"\n", 2, fh)
    ops.release(FILE, fh)
    assert content(ops) == b"{}\n"


def test_invalid_json_fails_flush_and_still_commits(ops: Stacfs) -> None:
    fh = ops.create(FILE, 0o644, os.O_WRONLY)
    ops.write(FILE, b"{", 0, fh)
    assert errno(lambda: ops.flush(FILE, fh)) == EINVAL
    assert state(ops) == "error"
    ops.release(FILE, fh)
    assert names(ops, MINE) == ["filter.json", "status.json"]


def test_touch_commits_nothing(ops: Stacfs) -> None:
    fh = ops.create(FILE, 0o644, os.O_WRONLY)
    ops.utimens(FILE, None)
    ops.flush(FILE, fh)
    ops.release(FILE, fh)
    assert state(ops) == "pending"


def test_truncate_after_open_cuts_the_open_draft(ops: Stacfs) -> None:
    put(ops, b'{"limit": 1, "ids": ["S2A_1"]}')
    fh = ops.open(FILE, os.O_WRONLY)
    ops.truncate(FILE, 0)
    ops.write(FILE, b"{}", 0, fh)
    ops.release(FILE, fh)
    assert content(ops) == b"{}"


def test_truncate_by_path(ops: Stacfs) -> None:
    put(ops, b'{"limit": 1}  ')
    ops.truncate(FILE, 12)
    assert content(ops) == b'{"limit": 1}'
    ops.truncate(FILE, 14)
    assert content(ops) == b'{"limit": 1}\0\0'
    assert errno(lambda: ops.truncate(None, 0)) == EBADF


def test_unlink_returns_to_pending(ops: Stacfs) -> None:
    put(ops, b"{}")
    ops.unlink(FILE)
    assert state(ops) == "pending"
    assert errno(lambda: ops.unlink(FILE)) == ENOENT


def test_bounds_and_wrong_handles(ops: Stacfs) -> None:
    fh = ops.create(FILE, 0o644, os.O_WRONLY)
    assert errno(lambda: ops.write(FILE, b"x", LARGEST, fh)) == EFBIG
    ops.release(FILE, fh)
    put(ops, b"{}")
    reading = ops.open(FILE, os.O_RDONLY)
    assert errno(lambda: ops.write(FILE, b"x", 0, reading)) == EBADF
    ops.release(FILE, reading)


def test_access_to_the_query_surface(ops: Stacfs) -> None:
    put(ops, b"{}")
    assert ops.access(FILE, os.W_OK) == 0
    assert errno(lambda: ops.access(f"{MINE}/status.json", os.W_OK)) == EACCES


def test_mkdir_above_the_limit(ops: Stacfs) -> None:
    ops.mkdir("/?q=two", 0o755)
    ops.mkdir("/?q=three", 0o755)
    assert errno(lambda: ops.mkdir("/?q=four", 0o755)) == ENOSPC
    ops.rmdir("/?q=two")
    ops.mkdir("/?q=four", 0o755)
    assert names(ops, "/")[-2:] == ["?q=three", "?q=four"]


def test_each_commit_gives_a_newer_mtime_below_the_directory(ops: Stacfs) -> None:
    status = f"{MINE}/status.json"
    times = [ops.getattr(status, None)["st_mtime"]]
    for data in (b'{"limit": 3}', b'{"limit": 4}'):
        put(ops, data)
        times.append(ops.getattr(status, None)["st_mtime"])
        assert ops.getattr(FILE, None)["st_mtime"] == times[-1]
    assert times == sorted(set(times))
    assert ops.getattr("/cdse/a%2Fb", None)["st_mtime"] == 0
