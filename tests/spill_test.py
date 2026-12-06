"""Whole bodies that a request got without asking go to the spool and keep the connection (§8.2, §9.4)."""

import http.server
import threading
from collections.abc import Iterator
from errno import EIO
from pathlib import Path

import httpx2
import pytest

from stacfs.config.net import Net
from stacfs.data.blocks import Blocks
from stacfs.data.reader import Reader
from stacfs.data.spool import Spool
from stacfs.errors import StacError
from stacfs.net.fetcher import Fetcher
from stacfs.net.guard import Guard
from stacfs.net.transport import Guarded

SMALL = bytes(range(256)) * 2
LARGE = bytes(range(256)) * 8192


class Counted(http.server.ThreadingHTTPServer):
    connections = 0
    gets = 0

    def handle_error(self, request: object, client_address: object) -> None:
        _ = (request, client_address)


class Unranged(http.server.BaseHTTPRequestHandler):
    """Ignores Range on ``/plain/*``; on ``/probe/*`` and ``/part/*`` refuses HEAD and fails ranges.

    A plain GET of ``/part/*`` gets a 206 with the first ten bytes.
    """

    protocol_version = "HTTP/1.1"

    def setup(self) -> None:
        super().setup()
        assert isinstance(self.server, Counted)
        self.server.connections += 1

    def do_HEAD(self) -> None:
        if self.path.startswith(("/probe/", "/part/")):
            self._send(405, b"")
        else:
            self._send(200, b"", length=len(self._body()))

    def do_GET(self) -> None:
        assert isinstance(self.server, Counted)
        self.server.gets += 1
        if self.path.startswith(("/probe/", "/part/")) and "Range" in self.headers:
            self._send(502, b"busy")
        elif self.path.startswith("/part/"):
            self.send_response(206)
            self.send_header("Content-Range", f"bytes 0-9/{len(SMALL)}")
            self.send_header("Content-Length", "10")
            self.end_headers()
            self.wfile.write(SMALL[:10])
        else:
            self._send(200, self._body())

    def _body(self) -> bytes:
        return LARGE if self.path.endswith("/large") else SMALL

    def _send(self, status: int, data: bytes, *, length: int | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(len(data) if length is None else length))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


@pytest.fixture
def server() -> Iterator[Counted]:
    served = Counted(("127.0.0.1", 0), Unranged)
    thread = threading.Thread(
        target=served.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    yield served
    served.shutdown()
    served.server_close()


@pytest.fixture
def reader(tmp_path: Path) -> Iterator[Reader]:
    spool = Spool(tmp_path, size=1 << 30, largest=1 << 30)
    with httpx2.Client(transport=Guarded(Guard(frozenset({"127.0.0.1"})))) as client:
        fetcher = Fetcher(client, (), Net(retries=0), spill=spool.fill)
        yield Reader(fetcher, Blocks.sized(1 << 24), spool, ttl=60.0)


def url(server: Counted, path: str) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}{path}"


def test_a_whole_reply_to_a_range_read_fills_the_spool(
    server: Counted, reader: Reader
) -> None:
    large = url(server, "/plain/large")
    assert reader.read(large, 300_000, 10, len(LARGE)) == LARGE[300_000:300_010]
    assert reader.read(large, 5, 10, len(LARGE)) == LARGE[5:15]
    assert reader.read(url(server, "/plain/small"), 1, 3, len(SMALL)) == SMALL[1:4]
    assert (server.gets, server.connections) == (2, 1)


def test_a_small_body_of_the_size_fallback_fills_the_spool(
    server: Counted, reader: Reader
) -> None:
    small = url(server, "/probe/small")
    assert reader.size(small, None) == len(SMALL)
    assert reader.read(small, 1, 3, len(SMALL)) == SMALL[1:4]
    assert (server.gets, server.connections) == (2, 1)


def test_a_large_body_of_the_size_fallback_is_not_read(
    server: Counted, reader: Reader
) -> None:
    large = url(server, "/probe/large")
    assert reader.size(large, None) == len(LARGE)
    assert reader.read(large, 1, 3, len(LARGE)) == LARGE[1:4]
    assert (server.gets, server.connections) == (3, 2)


def test_a_whole_reply_above_the_spool_limit_fails_and_leaves_no_file(
    server: Counted, tmp_path: Path
) -> None:
    spool = Spool(tmp_path, size=1 << 30, largest=len(SMALL))
    with httpx2.Client(transport=Guarded(Guard(frozenset({"127.0.0.1"})))) as client:
        fetcher = Fetcher(client, (), Net(retries=0), spill=spool.fill)
        reader = Reader(fetcher, Blocks.sized(1 << 24), spool, ttl=60.0)
        with pytest.raises(StacError) as err:
            reader.read(url(server, "/plain/large"), 0, 10, len(LARGE))
    assert err.value.code == EIO
    assert not list(tmp_path.iterdir())


def test_a_partial_body_of_the_size_fallback_is_not_spooled(
    server: Counted, reader: Reader, tmp_path: Path
) -> None:
    assert reader.size(url(server, "/part/small"), None) == len(SMALL)
    assert not list(tmp_path.iterdir())
