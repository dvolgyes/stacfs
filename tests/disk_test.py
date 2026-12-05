"""The cache directory and the mount directories (D35)."""

import fcntl
import os
import stat
from pathlib import Path

import pytest

from stacfs.disk.checked import checked
from stacfs.disk.home import home
from stacfs.disk.workdir import Workdir
from stacfs.invalid import Invalid

USER = Path("/home/u")


@pytest.mark.parametrize(
    ("env", "expected"),
    [
        ({"XDG_CACHE_HOME": "/var/cache/u"}, Path("/var/cache/u/stacfs")),
        ({}, USER / ".cache/stacfs"),
        ({"XDG_CACHE_HOME": ""}, USER / ".cache/stacfs"),
        ({"XDG_CACHE_HOME": "rel/cache"}, USER / ".cache/stacfs"),
    ],
)
def test_home(env: dict[str, str], expected: Path) -> None:
    assert home(env, USER) == expected


def mode(path: Path) -> int:
    return stat.S_IMODE(path.lstat().st_mode)


def test_checked_creates_a_private_directory(tmp_path: Path) -> None:
    root = tmp_path / "a" / "stacfs"
    assert checked(root, tmp_path / "mnt") is None
    assert mode(root) == 0o700


def test_checked_refusals(tmp_path: Path) -> None:
    mnt = tmp_path / "mnt"
    mnt.mkdir()
    (tmp_path / "real").mkdir()
    (tmp_path / "link").symlink_to(tmp_path / "real")
    (tmp_path / "file").write_text("x")
    for root, word in (
        (tmp_path / "link", "symlink"),
        (tmp_path / "file", "not a directory"),
        (mnt / "cache", "inside the mount point"),
        (mnt, "inside the mount point"),
    ):
        found = checked(root, mnt)
        assert isinstance(found, Invalid)
        assert word in found.reason
    assert not (mnt / "cache").exists()


def test_checked_refuses_a_directory_of_another_user(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = os.getuid()
    monkeypatch.setattr(os, "getuid", lambda: owner + 1)
    found = checked(tmp_path, tmp_path / "mnt")
    assert isinstance(found, Invalid)
    assert "owned by another user" in found.reason


def test_workdir_lifecycle_and_sweep(tmp_path: Path) -> None:
    first = Workdir(tmp_path)
    assert {p.name for p in first.path.iterdir()} == {"lock", "spool", "zips"}
    assert mode(first.path) == mode(first.path / "spool") == 0o700
    left = tmp_path / "mounts" / "left"
    (left / "spool").mkdir(parents=True)
    (left / "lock").touch()
    starting = tmp_path / "mounts" / "starting"
    starting.mkdir()
    (tmp_path / "mounts" / "alias").symlink_to(left)
    second = Workdir(tmp_path)
    assert second.sweep() == (left,)
    assert first.path.is_dir()
    assert starting.is_dir()
    assert first.path != second.path
    first.close()
    second.close()
    assert sorted(p.name for p in (tmp_path / "mounts").iterdir()) == [
        "alias",
        "starting",
    ]


def test_workdir_lock_is_held(tmp_path: Path) -> None:
    work = Workdir(tmp_path)
    fd = os.open(work.path / "lock", os.O_RDWR)
    try:
        with pytest.raises(BlockingIOError):
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        os.close(fd)
        work.close()
