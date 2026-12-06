"""Idle connections stay in the pool for 90 s (§9.4)."""

import http.server
import threading
from collections.abc import Iterator
from types import SimpleNamespace

import httpcore2._sync.http11
import httpx2
import pytest

from stacfs.net.guard import Guard
from stacfs.net.transport import Guarded


class Counted(http.server.ThreadingHTTPServer):
    connections = 0


class Small(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self) -> None:
        super().setup()
        assert isinstance(self.server, Counted)
        self.server.connections += 1

    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


@pytest.fixture
def server() -> Iterator[Counted]:
    served = Counted(("127.0.0.1", 0), Small)
    thread = threading.Thread(
        target=served.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    yield served
    served.shutdown()
    served.server_close()


@pytest.mark.parametrize(("idle", "connections"), [(45.0, 1), (95.0, 2)])
def test_an_idle_connection_is_reused_for_90_s(
    server: Counted, monkeypatch: pytest.MonkeyPatch, idle: float, connections: int
) -> None:
    now = [1000.0]
    monkeypatch.setattr(
        httpcore2._sync.http11, "time", SimpleNamespace(monotonic=lambda: now[0])
    )
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    with httpx2.Client(transport=Guarded(Guard(frozenset({"127.0.0.1"})))) as client:
        assert client.get(url).content == b"ok"
        now[0] += idle
        assert client.get(url).content == b"ok"
    assert server.connections == connections
