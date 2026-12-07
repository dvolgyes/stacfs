"""Unmount ends running sibling size requests at once (§8.3)."""

import http.server
import threading
import time
from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path

import httpx2
import pytest

from stacfs.cli.data import data
from stacfs.config.model import Config
from stacfs.net.reach import Reach
from stacfs.net.transport import Guarded
from stacfs.tally import Tally


class Slow(http.server.ThreadingHTTPServer):
    seen = threading.Event()
    release = threading.Event()

    def handle_error(self, request: object, client_address: object) -> None:
        _ = (request, client_address)


class Head(http.server.BaseHTTPRequestHandler):
    """Answers HEAD at once, but on ``/slow`` only after ``release`` or 10 s."""

    protocol_version = "HTTP/1.1"

    def do_HEAD(self) -> None:
        assert isinstance(self.server, Slow)
        if self.path == "/slow":
            self.server.seen.set()
            _ = self.server.release.wait(10)
        self.send_response(200)
        self.send_header("Content-Length", "100")
        self.end_headers()

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


@pytest.fixture
def server() -> Iterator[Slow]:
    served = Slow(("127.0.0.1", 0), Head)
    served.seen, served.release = threading.Event(), threading.Event()
    thread = threading.Thread(
        target=served.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    yield served
    served.release.set()
    served.shutdown()
    served.server_close()


def sizers() -> list[threading.Thread]:
    return [t for t in threading.enumerate() if t.name.startswith("stacfs-size")]


def test_unmount_ends_a_running_sibling_request_at_once(
    server: Slow, tmp_path: Path
) -> None:
    base = f"http://127.0.0.1:{server.server_address[1]}"
    a, b, slow = f"{base}/a", f"{base}/b", f"{base}/slow"
    stack = ExitStack()
    client = httpx2.Client(transport=Guarded(Reach.LOOPBACK))
    stack.callback(client.close)
    _, readers = data(
        {Reach.LOOPBACK: client}, (), Config(), tmp_path, stack, tally=Tally()
    )
    reader = readers[Reach.LOOPBACK]
    assert reader.size(a, None, siblings=lambda: [b, slow]) == 100
    assert reader.size(b, None, siblings=lambda: [slow]) == 100
    assert server.seen.wait(5)
    started = time.monotonic()
    stack.close()
    for thread in sizers():
        thread.join(1.0)
    assert time.monotonic() - started < 1.0
    assert not [t for t in sizers() if t.is_alive()]
