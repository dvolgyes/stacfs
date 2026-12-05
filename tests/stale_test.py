"""A commit drops the kernel's attributes of the files it changes (§11)."""

import os
from pathlib import Path

import pytest

from stacfs.fs.stacfs import Stacfs
from stacfs.paths.reserved import RESULT_FILES
from tests.fakes import make

MINE = "/cdse/a%2Fb/?q=mine"
INNER = f"{MINE}/?q=inner"
FILE = f"{MINE}/filter.json"


def files(folder: str) -> list[str]:
    return [folder, *(f"{folder}/{name}" for name in RESULT_FILES)]


CHANGED = sorted(set(files(MINE)) - {FILE})


@pytest.fixture
def dropped() -> list[str]:
    return []


@pytest.fixture
def ops(tmp_path: Path, dropped: list[str]) -> Stacfs:
    found = Stacfs(
        make(tmp_path),
        owner=(1, 1),
        mtime=0,
        close=lambda: None,
        invalidate=dropped.append,
    )
    found.mkdir(MINE, 0o755)
    return found


def write(ops: Stacfs, flags: int, *, flush: bool) -> None:
    fh = ops.open(FILE, flags)
    ops.write(FILE, b'{"limit": 1}', 0, fh)
    if flush:
        ops.flush(FILE, fh)
    ops.release(FILE, fh)


@pytest.mark.parametrize("flush", [True, False])
def test_a_commit_drops_its_directory_but_not_the_written_file(
    ops: Stacfs, dropped: list[str], *, flush: bool
) -> None:
    write(ops, os.O_WRONLY | os.O_TRUNC, flush=flush)
    assert sorted(dropped) == CHANGED


def test_truncate_and_unlink_drop_the_same_files(
    ops: Stacfs, dropped: list[str]
) -> None:
    ops.truncate(FILE, 0)
    assert sorted(dropped) == CHANGED
    dropped.clear()
    ops.unlink(FILE)
    assert sorted(dropped) == CHANGED


def test_a_commit_drops_the_directories_below(ops: Stacfs, dropped: list[str]) -> None:
    write(ops, os.O_WRONLY, flush=True)
    ops.mkdir(INNER, 0o755)
    dropped.clear()
    ops.mkdir("/cdse/a%2Fb/?q=mine2", 0o755)
    ops.truncate(FILE, 0)
    assert sorted(dropped) == sorted([*CHANGED, *files(INNER)])


def test_what_commits_nothing_drops_nothing(ops: Stacfs, dropped: list[str]) -> None:
    write(ops, os.O_WRONLY, flush=True)
    dropped.clear()
    ops.mkdir(INNER, 0o755)
    ops.release(FILE, ops.open(FILE, os.O_WRONLY))
    ops.getattr(f"{MINE}/status.json", None)
    ops.rmdir(INNER)
    ops.rmdir(MINE)
    assert not dropped
