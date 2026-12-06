"""The in-memory cache: bounds, time limits, single-flight (§13)."""

import threading
import time

import pytest

from stacfs.cache.bound import Bound
from stacfs.cache.memo import Memo


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def test_hit_does_not_load_again() -> None:
    memo: Memo[str, int] = Memo(Bound())
    calls: list[int] = []
    assert memo.get("a", lambda: calls.append(1) or 1) == 1
    assert memo.get("a", lambda: calls.append(2) or 2) == 1
    assert calls == [1]


def test_items_bound_evicts_least_recent() -> None:
    memo: Memo[str, int] = Memo(Bound(items=2))
    memo.put("a", 1)
    memo.put("b", 2)
    assert memo.find("a") == (1,)
    memo.put("c", 3)
    assert memo.find("b") is None
    assert memo.find("a") == (1,)


def test_holds_keeps_the_lru_order() -> None:
    memo: Memo[str, int] = Memo(Bound(items=2))
    memo.put("a", 1)
    memo.put("b", 2)
    assert memo.holds("a")
    memo.put("c", 3)
    assert not memo.holds("a")
    assert memo.holds("b")


def test_holds_ignores_expired_entries() -> None:
    clock = Clock()
    memo: Memo[str, int] = Memo(Bound(ttl=10), clock=clock)
    memo.put("a", 1)
    clock.now = 10.5
    assert not memo.holds("a")


def test_weight_bound_keeps_the_newest_even_when_heavy() -> None:
    memo: Memo[str, bytes] = Memo(Bound(weight=10), weigh=len)
    memo.put("a", b"12345")
    memo.put("b", b"123456")
    assert memo.find("a") is None
    memo.put("c", b"x" * 50)
    assert memo.values() == [b"x" * 50]


def test_ttl_expires() -> None:
    clock = Clock()
    memo: Memo[str, int] = Memo(Bound(ttl=10), clock=clock)
    memo.put("a", 1)
    clock.now = 10
    assert memo.find("a") == (1,)
    clock.now = 10.5
    assert memo.find("a") is None


def test_sliding_ttl_restarts_on_access() -> None:
    clock = Clock()
    memo: Memo[str, int] = Memo(Bound(ttl=10, sliding=True), clock=clock)
    memo.put("a", 1)
    for t in (8, 16, 24):
        clock.now = t
        assert memo.find("a") == (1,)
    clock.now = 35
    assert memo.find("a") is None


def test_failed_load_stores_nothing() -> None:
    memo: Memo[str, int] = Memo(Bound())

    def boom() -> int:
        raise OSError("down")

    with pytest.raises(OSError, match="down"):
        memo.get("a", boom)
    assert memo.get("a", lambda: 2) == 2


def test_concurrent_misses_load_once() -> None:
    memo: Memo[str, int] = Memo(Bound())
    calls: list[int] = []
    start = threading.Barrier(8)

    def load() -> int:
        calls.append(1)
        time.sleep(0.05)
        return 7

    def worker(out: list[int]) -> None:
        start.wait()
        out.append(memo.get("k", load))

    out: list[int] = []
    threads = [threading.Thread(target=worker, args=(out,)) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert out == [7] * 8
    assert len(calls) == 1


def test_drop_removes() -> None:
    memo: Memo[str, int] = Memo(Bound())
    memo.put("a", 1)
    memo.drop("a")
    memo.drop("a")
    assert memo.find("a") is None
