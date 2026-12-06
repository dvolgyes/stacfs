"""Background workers: jobs run, failures go to the log, close drops waiting jobs."""

import threading
from collections.abc import Iterator

import pytest
from loguru import logger

from stacfs.data.pool import Pool
from stacfs.errors import StacError


@pytest.fixture
def logged() -> Iterator[list[str]]:
    lines: list[str] = []
    sink = logger.add(lambda m: lines.append(m.record["level"].name), level="DEBUG")
    yield lines
    logger.remove(sink)


def fail() -> None:
    raise StacError(5, "no")


def broken() -> None:
    raise ValueError("bug")


def test_failed_jobs_go_to_the_log(logged: list[str]) -> None:
    pool = Pool(1, "pool-log")
    done = threading.Event()
    pool(fail)
    pool(broken)
    pool(done.set)
    assert done.wait(5)
    pool.close()
    assert logged == ["DEBUG", "ERROR"]


def test_close_drops_waiting_and_later_jobs() -> None:
    pool = Pool(1, "pool-close")
    started, gate = threading.Event(), threading.Event()
    ran: list[str] = []

    def hold() -> None:
        started.set()
        gate.wait(5)

    pool(hold)
    assert started.wait(5)
    pool(lambda: ran.append("waiting"))
    pool.close()
    pool(lambda: ran.append("later"))
    gate.set()
    for thread in threading.enumerate():
        if thread.name.startswith("pool-close"):
            thread.join(5)
    assert not ran
