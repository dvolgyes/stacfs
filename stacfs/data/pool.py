"""Background workers for jobs that nobody waits for (§8.4)."""

import threading
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor

from loguru import logger

from stacfs.errors import StacError

type Job = Callable[[], None]


class Pool:
    """A few worker threads; a job given after :meth:`close` is dropped.

    :ivar _lock: Orders :meth:`__call__` and :meth:`close`.
    :ivar _closed: Whether :meth:`close` ran.
    :ivar _workers: Runs the jobs.
    """

    _lock: threading.Lock
    _closed: bool
    _workers: ThreadPoolExecutor

    def __init__(self, workers: int, name: str) -> None:
        """Start a pool of ``workers`` threads whose names start with ``name``."""
        self._lock = threading.Lock()
        self._closed = False
        self._workers = ThreadPoolExecutor(workers, thread_name_prefix=name)

    def __call__(self, job: Job) -> None:
        """Run ``job`` in the background; its failure goes to the log."""
        with self._lock:
            if self._closed:
                return
            future = self._workers.submit(job)
        future.add_done_callback(_report)

    def close(self) -> None:
        """Drop the waiting jobs; jobs in progress finish."""
        with self._lock:
            self._closed = True
            self._workers.shutdown(wait=False, cancel_futures=True)


def _report(future: Future[None]) -> None:
    if future.cancelled():
        return
    exc = future.exception()
    if isinstance(exc, StacError):
        logger.debug("background job failed: {}", exc)
    elif exc is not None:
        logger.opt(exception=exc).error("background job failed")
