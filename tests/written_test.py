"""Written-form query directories: mkdir, rmdir, and committed filters (§6.2, §6.3)."""

import json
from collections.abc import Callable
from errno import EEXIST, ENOENT, ENOSPC, EROFS
from pathlib import Path

import pytest

from stacfs.errors import StacError
from stacfs.nodes.blob import Blob
from stacfs.nodes.mkdir import mkdir
from stacfs.nodes.mount import Mount
from stacfs.nodes.rmdir import rmdir
from stacfs.paths.reserved import RESULT_FILES
from tests.fakes import cat, ls, make, node, searches

COLL = "/cdse/a%2Fb"
MINE = f"{COLL}/?search=mine"


@pytest.fixture
def mount(tmp_path: Path) -> Mount:
    found = make(tmp_path)
    mkdir(found, MINE)
    return found


def commit(mount: Mount, path: str, data: bytes | None) -> None:
    assert mount.queries.commit(tuple(path.split("/")[1:]), data)


def errno(action: Callable[[Mount, str], object], mount: Mount, path: str) -> int:
    with pytest.raises(StacError) as err:
        action(mount, path)
    return err.value.code


def state(mount: Mount, path: str) -> dict[str, object]:
    found = json.loads(cat(mount, f"{path}/status.json"))
    assert isinstance(found, dict)
    return found


def test_registered_directory_is_listed_with_the_typed_alias(mount: Mount) -> None:
    assert ls(mount, COLL)[-1] == "?search=mine"
    assert errno(mkdir, mount, MINE) == EEXIST
    assert errno(node, mount, f"{COLL}/?q=other") == ENOENT


def test_pending_directory_holds_only_its_status(mount: Mount) -> None:
    assert ls(mount, MINE) == ["status.json"]
    pending = state(mount, MINE)
    assert (pending["state"], pending["name"]) == ("pending", "mine")
    assert errno(node, mount, f"{MINE}/filter.json") == ENOENT
    assert errno(node, mount, f"{MINE}/results.tsv") == ENOENT


def test_committed_filter_runs_like_the_path_form(mount: Mount) -> None:
    commit(mount, MINE, b'{"limit": 1}')
    assert ls(mount, MINE) == [*RESULT_FILES, "S2A_1", "@page"]
    assert cat(mount, f"{MINE}/filter.json") == b'{"limit": 1}'
    found = node(mount, f"{MINE}/filter.json")
    assert isinstance(found, Blob)
    assert found.writable
    before = searches(mount)
    assert cat(mount, f"{COLL}/?q=limit=1/count.txt") == b"unknown\n"
    assert searches(mount) == before


def test_invalid_filter_is_reported_in_status(mount: Mount) -> None:
    commit(mount, MINE, b'{"limit": ')
    assert ls(mount, MINE) == ["filter.json", "status.json"]
    failed = state(mount, MINE)
    assert failed["state"] == "error"
    assert isinstance(failed["error"], dict)
    assert "not JSON" in failed["error"]["message"]
    assert errno(node, mount, f"{MINE}/results.tsv") == ENOENT


def test_unlink_returns_to_pending(mount: Mount) -> None:
    commit(mount, MINE, b"{}")
    commit(mount, MINE, None)
    assert ls(mount, MINE) == ["status.json"]


def test_enclosing_segments_combine_with_the_written_filter(mount: Mount) -> None:
    outer = "/cdse/?q=ids=S2A_1/?q=mine"
    mkdir(mount, outer)
    commit(mount, outer, b'{"limit": 3}')
    assert state(mount, outer)["effective"] == {
        "ids": ["S2A_1"],
        "limit": 3,
    }
    assert ls(mount, f"{outer}/a%2Fb")[:1] == ["S2A_1"]


def test_mkdir_refusals(mount: Mount) -> None:
    assert errno(mkdir, mount, f"{COLL}/plain") == EROFS
    assert errno(mkdir, mount, f"{COLL}/?q=limit=2") == EEXIST
    assert errno(mkdir, mount, f"{MINE}/?q=inner") == EROFS
    mkdir(mount, "/?q=two")
    mkdir(mount, "/nbs/?q=three")
    assert errno(mkdir, mount, "/?q=four") == ENOSPC


def test_rmdir_removes_nested_registrations(mount: Mount) -> None:
    commit(mount, MINE, b"{}")
    mkdir(mount, f"{MINE}/?q=inner")
    rmdir(mount, MINE)
    assert "?search=mine" not in ls(mount, COLL)
    assert mount.queries.find((*MINE.split("/")[1:], "?q=inner")) is None
    assert errno(rmdir, mount, MINE) == ENOENT
    assert errno(rmdir, mount, f"{COLL}/?q=limit=2") == EROFS
    assert errno(rmdir, mount, COLL) == EROFS
