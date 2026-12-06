"""A windowed download that stops early keeps its connection when little is left (§9.4)."""

import http.server
import threading
from collections.abc import Iterator

import httpx2
import pytest

from stacfs.config.net import Net
from stacfs.net.fetcher import Fetcher
from stacfs.net.guard import Guard
from stacfs.net.transport import Guarded
from stacfs.net.window import Window

DATA = bytes(range(256)) * 16384
MIB = 1 << 20


class Counted(http.server.ThreadingHTTPServer):
    connections = 0

    def handle_error(self, request: object, client_address: object) -> None:
        _ = (request, client_address)


class Ranged(http.server.BaseHTTPRequestHandler):
    """Answers ``bytes=a-b`` with a 206 of ``DATA``."""

    protocol_version = "HTTP/1.1"

    def setup(self) -> None:
        super().setup()
        assert isinstance(self.server, Counted)
        self.server.connections += 1

    def do_GET(self) -> None:
        first, last = (int(x) for x in self.headers["Range"][6:].split("-"))
        self.send_response(206)
        self.send_header("Content-Range", f"bytes {first}-{last}/{len(DATA)}")
        self.send_header("Content-Length", str(last - first + 1))
        self.end_headers()
        self.wfile.write(DATA[first : last + 1])

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


class Stop:
    """Takes ``left`` bytes, then takes no more."""

    def __init__(self, left: int) -> None:
        self.left = left

    def __call__(self, chunk: bytes) -> int:
        took = min(len(chunk), self.left)
        self.left -= took
        return took


@pytest.fixture
def server() -> Iterator[Counted]:
    served = Counted(("127.0.0.1", 0), Ranged)
    thread = threading.Thread(
        target=served.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    yield served
    served.shutdown()
    served.server_close()


@pytest.fixture
def fetcher() -> Iterator[Fetcher]:
    with httpx2.Client(transport=Guarded(Guard(frozenset({"127.0.0.1"})))) as client:
        yield Fetcher(client, (), Net(retries=0))


@pytest.mark.parametrize(("window", "connections"), [(MIB + MIB // 2, 1), (4 * MIB, 2)])
def test_a_download_that_stops_early_reads_a_rest_of_at_most_1_mib(
    server: Counted, fetcher: Fetcher, window: int, connections: int
) -> None:
    url = f"http://127.0.0.1:{server.server_address[1]}/x"
    took = fetcher.download(url, Stop(MIB), window, window=Window(0, window))
    assert took == MIB
    assert fetcher.read(url, Window(5, 9)) == DATA[5:9]
    assert server.connections == connections
