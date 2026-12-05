"""A real kernel mount: listings with attributes change no result and spare lookups (§11)."""

import json
import os
import shutil
import stat as st
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import pytest

from stacfs._vendor.mfusepy import fuse_invalidate_path
from stacfs.cli.launch import launch
from stacfs.fs.stacfs import Stacfs
from tests.fakes import make

ROOT = Path(__file__).parents[1]

pytestmark = [
    pytest.mark.mount,
    pytest.mark.skipif(
        not (Path("/dev/fuse").exists() and shutil.which("fusermount3")),
        reason="needs /dev/fuse and fusermount3",
    ),
]

type Row = tuple[str, ...]

SHORT = {"limit": 1}
LONG = {"limit": 22, "sortby": [{"field": "datetime", "direction": "desc"}]}


@dataclass(frozen=True)
class Walk:
    """What a walk of the mount saw, and the ``getattr`` paths it caused."""

    rows: dict[str, Row]
    looked: list[str]


class Recording(Stacfs):
    """Records the path of each ``getattr``; writes them to ``log`` at unmount."""

    log: Path
    seen: list[str]

    def getattr(self, path: str | None, fh: int | None) -> dict[str, int]:
        """Record ``path``, then answer as the mount does."""
        self.seen.append(str(path))
        return super().getattr(path, fh)

    def destroy(self, path: str) -> None:
        """Release the mount, then write the recorded paths."""
        super().destroy(path)
        self.log.write_text("".join(f"{p}\n" for p in self.seen))


class Plain(Recording):
    """Sends listings without attributes."""

    use_readdir_plus = False


def main(mountpoint: str, plus: str, log: str) -> None:
    """Serve the fake tree at ``mountpoint`` until unmount.

    ``plus`` is ``1`` to send attributes with listings and ``0`` not to.
    """
    with tempfile.TemporaryDirectory() as tmp:
        kind = Recording if plus == "1" else Plain
        ops = kind(
            make(Path(tmp)),
            owner=(os.getuid(), os.getgid()),
            mtime=7,
            close=lambda: None,
            invalidate=fuse_invalidate_path,
        )
        ops.log, ops.seen = Path(log), []
        launch(ops, Path(mountpoint), foreground=True, debug=False)


@contextmanager
def mounted(base: Path, *, plus: bool) -> Generator[Path]:
    """Mount the fake tree below ``base``; unmount at exit.

    The ``getattr`` paths go to ``base / "getattr.log"`` at unmount.
    """
    mnt, log = base / "mnt", base / "getattr.log"
    mnt.mkdir(parents=True)
    code = "import sys; from tests.mount_test import main; main(*sys.argv[1:])"
    args = [sys.executable, "-c", code, str(mnt), str(int(plus)), str(log)]
    proc = subprocess.Popen(args, cwd=ROOT, stderr=subprocess.DEVNULL)
    try:
        ready(mnt, proc)
        yield mnt
    finally:
        subprocess.run(["fusermount3", "-u", str(mnt)], check=False)
        proc.wait(timeout=10)


def serve(base: Path, *, plus: bool) -> Walk:
    """Mount the fake tree below ``base``, walk it, and unmount."""
    with mounted(base, plus=plus) as mnt:
        rows = dict(walk(mnt))
    return Walk(rows, (base / "getattr.log").read_text().splitlines())


def ready(mnt: Path, proc: subprocess.Popen[bytes]) -> None:
    """Wait until ``mnt`` is mounted; fail when the server exits first."""
    deadline = time.monotonic() + 10
    while not os.path.ismount(mnt):
        assert proc.poll() is None, "the server exited before mounting"
        assert time.monotonic() < deadline, "no mount after 10 s"
        time.sleep(0.02)


def walk(mnt: Path) -> Iterator[tuple[str, Row]]:
    """Yield the mount path and the ``lstat`` fields of every entry, or its errno.

    Each entry gets one ``lstat`` as it is listed, before any read of it:
    the kernel asks again for the attributes of a node after a ``readlink``,
    ``read``, or ``readdir`` of it, because these make its atime stale.
    """
    todo = [mnt]
    while todo:
        top = todo.pop()
        with os.scandir(top) as listing:
            for entry in listing:
                path = Path(entry.path)
                key = "/" + str(path.relative_to(mnt))
                try:
                    found = path.lstat()
                except OSError as error:
                    yield key, ("error", str(error.errno))
                    continue
                if st.S_ISDIR(found.st_mode):
                    todo.append(path)
                target = os.readlink(path) if st.S_ISLNK(found.st_mode) else ""
                fields = (found.st_mode, found.st_size, found.st_mtime_ns, found.st_ino)
                yield key, (*map(str, fields), target)


@pytest.fixture(scope="module")
def walks(tmp_path_factory: pytest.TempPathFactory) -> tuple[Walk, Walk]:
    base = tmp_path_factory.mktemp("mount")
    with ThreadPoolExecutor(2) as pool:
        plus = pool.submit(serve, base / "plus", plus=True)
        plain = pool.submit(serve, base / "plain", plus=False)
        return plus.result(), plain.result()


def settled(rows: dict[str, Row]) -> set[str]:
    """Return the directories, symlinks, and JSON files of the walk."""
    return {
        path
        for path, row in rows.items()
        if row[0] != "error" and (not st.S_ISREG(int(row[0])) or path.endswith(".json"))
    }


def test_attributes_change_no_result(walks: tuple[Walk, Walk]) -> None:
    plus, plain = walks
    assert len(plus.rows) > 200
    assert plus.rows == plain.rows


def test_known_entries_are_not_looked_up(walks: tuple[Walk, Walk]) -> None:
    plus, plain = walks
    known = settled(plus.rows)
    assert known <= set(plain.looked)
    assert not known & set(plus.looked)


def test_each_entry_is_looked_up_at_most_once(walks: tuple[Walk, Walk]) -> None:
    plus, _ = walks
    looked = [p for p in plus.looked if p in plus.rows]
    assert len(looked) == len(set(looked))


def test_a_rewritten_filter_is_seen_at_once(tmp_path: Path) -> None:
    """A ``stat`` after a read caches fresh attributes; the rewrite must drop them."""
    with mounted(tmp_path, plus=True) as mnt:
        mine = mnt / "cdse" / "a%2Fb" / "?q=mine"
        mine.mkdir()
        seen = []
        for body in (SHORT, LONG):
            (mine / "filter.json").write_text(json.dumps(body))
            seen.append(json.loads((mine / "status.json").read_bytes())["effective"])
            (mine / "status.json").stat()
    assert [e["limit"] for e in seen] == [1, 22]
