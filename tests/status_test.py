"""The error lines of each provider, in ``/{p}/status.jsonl`` (§12)."""

import json
import os
import time
from errno import EIO, ENOENT
from pathlib import Path

import pytest
from loguru import logger

from stacfs._vendor.mfusepy import FuseOSError
from stacfs.early import early
from stacfs.errorlog import ErrorLog
from stacfs.fs.stacfs import Stacfs
from stacfs.watch import watch
from tests.fakes import make

PROVIDERS = ("mpc", "cdse")
WORD = "hunter2"


def lines(log: ErrorLog, name: str | None = None) -> list[dict[str, object]]:
    found = log.lines() if name is None else log.status(name)
    return [json.loads(line) for line in bytes(found).splitlines()]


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
    assert [f["provider"] for f in lines(log)] == ["mpc", "cdse", None]


def test_a_status_keeps_its_last_lines() -> None:
    log = ErrorLog(providers=PROVIDERS, kept=3)
    for n in range(5):
        log.add(f"/mpc/{n}", "m")
    assert [f["path"] for f in lines(log, "mpc")] == ["/mpc/2", "/mpc/3", "/mpc/4"]


def test_an_error_without_errno_has_null() -> None:
    log = ErrorLog(providers=PROVIDERS)
    log.add("/mpc", "a note")
    assert lines(log, "mpc")[0]["errno"] is None


def test_a_failure_is_logged_as_an_error_and_a_note_as_a_warning(
    records: list[tuple[str, str]],
) -> None:
    log = ErrorLog(providers=PROVIDERS)
    log.add("/mpc/c/i/B04.tif", f"GET https://a.example/b?sig={WORD}", code=EIO)
    log.add("/mpc", "a note")
    assert records == [
        ("ERROR", "/mpc/c/i/B04.tif: GET https://a.example/b?sig=REDACTED (EIO)"),
        ("WARNING", "/mpc: a note"),
    ]


def test_a_note_has_no_path_and_no_credential() -> None:
    log = ErrorLog(providers=PROVIDERS)
    log.note(f"GET https://a.example/b?sig={WORD}: ReadTimeout; retry 1 of 3")
    [found] = lines(log)
    assert (found["provider"], found["path"], found["errno"]) == (None, None, None)
    assert WORD not in str(found["message"])
    assert str(found["message"]).startswith("GET https://a.example/b?sig=REDACTED")
    assert str(found["message"]).endswith("ReadTimeout; retry 1 of 3")
    assert bytes(log.status("mpc")) == b""


def test_early_lines_move_to_the_log_once_with_their_times() -> None:
    keep = early()
    logger.info("quiet")
    logger.warning("first")
    log = ErrorLog(providers=PROVIDERS)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(0))
    log.note("old", at=0)
    sink = keep(log)
    logger.warning("second")
    logger.remove(sink)
    logger.warning("late")
    assert [f["message"] for f in lines(log)] == ["old", "first", "second"]
    assert lines(log)[0]["time"] == stamp
    assert lines(log)[1]["time"] != stamp


def test_a_watched_log_keeps_each_warning_and_error_once() -> None:
    log = ErrorLog(providers=PROVIDERS)
    sink = watch(log)
    logger.info("quiet")
    logger.warning("retry {}", 1)
    logger.error("broken")
    log.add("/mpc/x", "failed", code=EIO)
    logger.remove(sink)
    logger.warning("late")
    assert [(f["path"], f["message"]) for f in lines(log)] == [
        (None, "retry 1"),
        (None, "broken"),
        ("/mpc/x", "failed"),
    ]


def test_a_name_that_is_not_a_provider_keeps_no_status() -> None:
    log = ErrorLog(providers=PROVIDERS)
    log.add("/nope/x", "m")
    log.add("/?q=a/nope/x", "m")
    assert bytes(log.status("nope")) == b""
    assert bytes(log.status("mpc")) == b""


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


@pytest.mark.parametrize(
    "secret",
    [
        f"https://user:{WORD}@data.example/a.tif",
        f"https://data.example/a.tif?se=2026&sig={WORD}",
        f"s3://bucket/a.tif?X-Amz-Signature={WORD}",
    ],
)
def test_no_log_holds_a_credential_of_a_url(secret: str) -> None:
    log = ErrorLog(providers=PROVIDERS)
    log.add(f"/mpc/{secret}", f"GET {secret}: HTTP 500", code=EIO)
    assert WORD.encode() not in bytes(log.lines())
    assert WORD.encode() not in bytes(log.status("mpc"))
    assert "data.example" in str(lines(log)) or "bucket" in str(lines(log))


def test_the_mount_log_keeps_its_last_lines() -> None:
    log = ErrorLog(size=2)
    for n in range(3):
        log.add(f"/x/{n}", "m")
    assert [f["path"] for f in lines(log)] == ["/x/1", "/x/2"]
