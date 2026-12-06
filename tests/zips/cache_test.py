"""On-demand extraction through the zip cache (§8.7, D34)."""

import os
import threading
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from stacfs.errors import StacError
from stacfs.zips.hold import Hold
from tests.zips.packed import DEFLATED, STORED, pack
from tests.zips.rig import Net, Rig, rig, shape

BODY = {n: bytes([i]) * 3000 for i, n in enumerate("abcd", 1)}
URL, OTHER = "https://x/z.zip", "https://y/z.zip"
ZIP = pack(*((n, b, STORED) for n, b in BODY.items()))
SIZE = len(BODY["a"])


def offsets(rig: Rig, url: str = URL) -> dict[int, str]:
    found = shape(rig.net.zips[url])
    return {m.offset: m.name for m in found.files.values()}


def starts(rig: Rig, url: str = URL) -> list[str]:
    where = offsets(rig, url)
    return [where.get(at, str(at)) for u, at in rig.net.asked if u == url]


def test_a_read_waits_for_the_member_and_the_rest_follows(tmp_path: Path) -> None:
    r = rig(tmp_path, Net({URL: ZIP}))
    holds = {n: r.open(URL, n) for n in "cab"}
    assert {n: r.read(h) for n, h in holds.items()} == {n: BODY[n] for n in "cab"}
    assert starts(r)[0] == "c"
    assert "a" in starts(r)


def test_reads_take_an_offset(tmp_path: Path) -> None:
    data = pack(("t", b"0123456789" * 500, DEFLATED))
    r = rig(tmp_path, Net({URL: data}))
    assert r.cache.read(r.open(URL, "t"), 5, 3) == b"567"


def test_a_failed_member_gives_eio(tmp_path: Path) -> None:
    data = bytearray(ZIP)
    b = shape(ZIP).files["b",]
    data[b.offset + 31] ^= 1
    r = rig(tmp_path, Net({URL: bytes(data)}))
    with pytest.raises(StacError, match="CRC-32") as err:
        r.read(r.open(URL, "b"))
    assert err.value.code == 5
    assert r.read(r.open(URL, "c")) == BODY["c"]
    assert "1/1.part" not in r.files()


def test_a_far_member_restarts_the_stream_after_the_wanted_one(tmp_path: Path) -> None:
    paused = threading.Event()
    r = rig(tmp_path, Net({URL: ZIP}, chunk=1000, paused=paused), jump=0)
    a = r.open(URL, "a")
    assert r.net.blocked.wait(5)
    c = r.open(URL, "c")
    paused.set()
    assert (r.read(a), r.read(c)) == (BODY["a"], BODY["c"])
    assert starts(r)[:2] == ["a", "c"]


def test_a_member_no_read_waits_for_is_abandoned(tmp_path: Path) -> None:
    paused = threading.Event()
    b = shape(ZIP).files["b",]
    net = Net({URL: ZIP}, chunk=1000, paused=paused, pause_at=b.offset + 100)
    r = rig(tmp_path, net, jump=0)
    assert r.read(r.open(URL, "a")) == BODY["a"]
    assert r.net.blocked.wait(5)
    d = r.open(URL, "d")
    paused.set()
    assert r.read(d) == BODY["d"]
    assert starts(r)[:2] == ["a", "d"]
    assert [r.read(r.open(URL, n)) for n in "bc"] == [BODY["b"], BODY["c"]]
    assert r.space.used == 4 * SIZE
    assert not [f for f in r.files() if f.endswith(".part")]


def test_a_stream_within_the_jump_distance_serves_the_next_open(tmp_path: Path) -> None:
    paused = threading.Event()
    r = rig(tmp_path, Net({URL: ZIP}, chunk=1000, paused=paused))
    a = r.open(URL, "a")
    assert r.net.blocked.wait(5)
    c = r.open(URL, "c")
    paused.set()
    assert (r.read(c), r.read(a)) == (BODY["c"], BODY["a"])
    assert starts(r) == ["a"]


def test_failed_streams_fail_the_waiting_read(tmp_path: Path) -> None:
    r = rig(tmp_path, Net({URL: ZIP}, fail=True), retries=2)
    with pytest.raises(StacError, match="ReadError"):
        r.read(r.open(URL, "b"))
    assert len(r.net.asked) == 3
    r.net.fail = False
    assert r.read(r.open(URL, "b")) == BODY["b"]


def test_a_short_stream_counts_as_a_failure(tmp_path: Path) -> None:
    r = rig(tmp_path, Net({URL: ZIP}, cut=100), retries=0)
    with pytest.raises(StacError, match="ended early"):
        r.read(r.open(URL, "a"))


@pytest.mark.skipif(os.geteuid() == 0, reason="root writes anywhere")
def test_an_unwritable_cache_fails_the_read_and_frees_its_bytes(tmp_path: Path) -> None:
    paused = threading.Event()
    r = rig(tmp_path, Net({URL: ZIP}, paused=paused, pause_at=0), retries=0)
    hold = r.open(URL, "a")
    assert r.net.blocked.wait(5)
    (folder,) = tmp_path.iterdir()
    folder.chmod(0o500)
    paused.set()
    try:
        with pytest.raises(StacError, match="could not be written") as err:
            r.read(hold)
    finally:
        folder.chmod(0o700)
    assert err.value.code == 5
    assert r.space.used == 0


def test_a_member_larger_than_the_cache_gives_eio(tmp_path: Path) -> None:
    r = rig(tmp_path, Net({URL: ZIP}), cache=SIZE - 1)
    with pytest.raises(StacError, match="zip_cache_bytes"):
        r.read(r.open(URL, "a"))


def test_background_extraction_stops_when_full(tmp_path: Path) -> None:
    r = rig(tmp_path, Net({URL: ZIP}), cache=2 * SIZE)
    assert r.read(r.open(URL, "c")) == BODY["c"]
    assert r.read(r.open(URL, "a")) == BODY["a"]
    assert r.space.used == 2 * SIZE
    assert sorted(r.files()) == ["1/0", "1/2"]


def test_a_requested_member_removes_members_of_older_zips(tmp_path: Path) -> None:
    r = rig(tmp_path, Net({URL: ZIP, OTHER: ZIP}), cache=2 * SIZE)
    first = r.open(URL, "a")
    assert r.read(first) == BODY["a"]
    r.cache.release(first)
    assert r.read(r.open(URL, "b")) == BODY["b"]
    assert r.read(r.open(OTHER, "c")) == BODY["c"]
    assert r.space.used <= 2 * SIZE
    assert "2/2" in r.files()


def test_a_held_member_is_never_removed(tmp_path: Path) -> None:
    r = rig(tmp_path, Net({URL: ZIP, OTHER: ZIP}), count=1)
    held = r.open(URL, "a")
    assert r.read(held) == BODY["a"]
    assert r.read(r.open(OTHER, "a")) == BODY["a"]
    assert r.read(held) == BODY["a"]
    assert "1/0" in r.files()
    r.cache.release(held)
    assert "1/0" not in r.files()


def test_an_idle_zip_is_dropped(tmp_path: Path) -> None:
    r = rig(tmp_path, Net({URL: ZIP, OTHER: ZIP}), idle=10)
    h = r.open(URL, "a")
    r.read(h)
    r.cache.release(h)
    r.now[0] = 11
    r.open(OTHER, "a")
    assert [z.origin.url for z in r.space.zips()] == [OTHER]


def test_a_read_of_a_zip_dropped_as_idle_ends(tmp_path: Path) -> None:
    one = pack(("a", BODY["a"], STORED))
    r = rig(tmp_path, Net({URL: ZIP, OTHER: one}), idle=10)
    other = r.open(OTHER, "a")
    r.read(other)
    r.net.paused, r.net.pause_at = threading.Event(), 0
    hold = r.open(URL, "a")
    assert r.net.blocked.wait(5)
    r.now[0] = 5
    errors: list[StacError] = []
    reader = threading.Thread(target=lambda: errors.append(failure(r, hold)))
    reader.start()
    until(lambda: hold.archive.status.last == 5)
    r.now[0] = 16
    r.read(other)
    r.cache.release(r.open(OTHER, "a"))
    reader.join(5)
    r.net.paused.set()
    assert not reader.is_alive()
    assert "left the zip cache" in str(errors[0])


def until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 5
    while not check():
        assert time.monotonic() < deadline
        time.sleep(0.001)


def failure(r: Rig, hold: Hold) -> StacError:
    with pytest.raises(StacError) as err:
        r.read(hold)
    return err.value


def test_another_size_drops_the_extracted_members(tmp_path: Path) -> None:
    r = rig(tmp_path, Net({URL: ZIP}))
    h = r.open(URL, "a")
    r.read(h)
    r.cache.release(h)
    longer = pack(*((n, b, STORED) for n, b in BODY.items()), ("e", b"e", STORED))
    r.net.zips[URL] = longer
    assert r.read(r.open(URL, "e")) == b"e"
    until(lambda: not h.archive.status.running)
    assert all(f.startswith("2/") for f in r.files())


def test_close_drops_every_zip_and_its_members(tmp_path: Path) -> None:
    r = rig(tmp_path, Net({URL: ZIP}))
    h = r.open(URL, "a")
    r.read(h)
    r.cache.release(h)
    r.cache.close()
    assert not r.space.zips()
    assert "1/0" not in r.files()


def test_a_stream_asks_for_chained_windows_of_at_most_16_mib(tmp_path: Path) -> None:
    big = {n: os.urandom(12 << 20) for n in "ab"}
    data = pack(*((n, b, STORED) for n, b in big.items()))
    r = rig(tmp_path, Net({URL: data}, chunk=1 << 20))
    holds = {n: r.open(URL, n) for n in "ab"}
    assert {n: r.read(h) for n, h in holds.items()} == big
    first, second = r.net.windows
    assert (first.start, first.stop - first.start) == (0, 16 << 20)
    assert second.start == first.stop
