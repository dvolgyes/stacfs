"""The error lines of each provider, in ``/{p}/status.jsonl`` (§12)."""

import json
import os
from errno import EIO, ENOENT
from pathlib import Path

import pytest

from stacfs._vendor.mfusepy import FuseOSError
from stacfs.errorlog import ErrorLog
from stacfs.fs.stacfs import Stacfs
from tests.fakes import make

PROVIDERS = ("mpc", "cdse")


def lines(log: ErrorLog, name: str) -> list[dict[str, object]]:
    return [json.loads(line) for line in log.status(name).splitlines()]


def test_an_error_goes_to_the_status_of_its_provider() -> None:
    log = ErrorLog(providers=PROVIDERS)
    log.add("/mpc/c/i/B04.tif", "GET a.example/b: ConnectError", code=EIO)
    log.add("/?q=limit=2/cdse/c", "bad value", code=ENOENT)
    log.add("/.stac/stats.json", "elsewhere")
    found = lines(log, "mpc")
    assert [(f["path"], f["errno"], f["message"]) for f in found] == [
        ("/mpc/c/i/B04.tif", "EIO", "GET a.example/b: ConnectError")
    ]
    assert str(found[0]["time"]).endswith("Z")
    assert [f["path"] for f in lines(log, "cdse")] == ["/?q=limit=2/cdse/c"]
    assert log.text().count("\n") == 3


def test_a_status_keeps_its_last_lines() -> None:
    log = ErrorLog(providers=PROVIDERS, kept=3)
    for n in range(5):
        log.add(f"/mpc/{n}", "m")
    assert [f["path"] for f in lines(log, "mpc")] == ["/mpc/2", "/mpc/3", "/mpc/4"]


def test_an_error_without_errno_has_null() -> None:
    log = ErrorLog(providers=PROVIDERS)
    log.add("/mpc", "a note")
    assert lines(log, "mpc")[0]["errno"] is None


def test_a_name_that_is_not_a_provider_keeps_no_status() -> None:
    log = ErrorLog(providers=PROVIDERS)
    log.add("/nope/x", "m")
    log.add("/?q=a/nope/x", "m")
    assert log.status("nope") == b""
    assert log.status("mpc") == b""


def test_each_provider_lists_its_status_file(tmp_path: Path) -> None:
    ops = Stacfs(
        make(tmp_path),
        owner=(1000, 100),
        mtime=0,
        close=lambda: None,
        invalidate=lambda _: None,
    )
    assert "status.jsonl" in [n for n, _, _ in ops.readdir("/cdse", 0)]
    assert ops.getattr("/cdse/status.jsonl", None)["st_size"] == 0
    with pytest.raises(FuseOSError):
        ops.getattr("/cdse/?q=limit=0", None)
    fh = ops.open("/cdse/status.jsonl", os.O_RDONLY)
    found = json.loads(ops.read("/cdse/status.jsonl", 1 << 16, 0, fh))
    ops.release("/cdse/status.jsonl", fh)
    assert (found["path"], found["errno"]) == ("/cdse/?q=limit=0", "ENOENT")
