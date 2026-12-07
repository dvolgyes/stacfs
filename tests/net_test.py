"""Transport primitives: address policy, guard, redaction, retry, ranges (§8.2, §9)."""

import http.server
import json
import socket
import threading
from collections.abc import Iterator
from contextlib import ExitStack
from datetime import UTC, datetime
from errno import EACCES
from pathlib import Path

import httpcore2
import httpx2
import pytest

from stacfs.cli.data import data
from stacfs.config.model import Config
from stacfs.config.net import Net
from stacfs.errors import StacError
from stacfs.net.bare import bare
from stacfs.net.fetcher import Fetcher
from stacfs.net.guard import Guard
from stacfs.net.measure import Measure
from stacfs.net.reach import Reach
from stacfs.net.redact import redact
from stacfs.net.retry import wait
from stacfs.net.transport import Guarded
from stacfs.net.window import Window
from stacfs.tally import Tally


class Ok(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


@pytest.fixture
def local() -> Iterator[int]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ok)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


class Counted(http.server.ThreadingHTTPServer):
    connections = 0
    busy = 0

    def handle_error(self, request: object, client_address: object) -> None:
        _ = (request, client_address)


REPLIES = {
    "/doc": (200, {"Content-Type": "application/json"}, b'{"ok": true}'),
    "/moved": (302, {"Location": "/doc"}, b"moved"),
    "/missing": (404, {}, b"<Error><Code>NoSuchKey</Code></Error>"),
    "/huge": (404, {}, b"x" * (1 << 20)),
    "/busy": (503, {"Retry-After": "0"}, b"busy"),
    "/unsized.tif": (206, {"Content-Range": "bytes 0-0/1000"}, b"x"),
}


class Sized(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self) -> None:
        super().setup()
        assert isinstance(self.server, Counted)
        self.server.connections += 1

    def do_HEAD(self) -> None:
        self.send_response(200)
        if self.path != "/unsized.tif":
            self.send_header("Content-Length", "1000")
        self.end_headers()

    def do_GET(self) -> None:
        assert isinstance(self.server, Counted)
        path = self.path
        if path == "/busy":
            self.server.busy += 1
            path = "/busy" if self.server.busy == 1 else "/doc"
        status, headers, data = REPLIES[path]
        if path == "/unsized.tif":
            assert self.headers["Range"] == "bytes=0-0"
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format: str, *args: object) -> None:
        _ = (format, args)


@pytest.fixture
def keepalive() -> Iterator[Counted]:
    server = Counted(("127.0.0.1", 0), Sized)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def test_sizes_reuse_one_connection(keepalive: Counted) -> None:
    url = f"http://127.0.0.1:{keepalive.server_address[1]}/a.tif"
    with httpx2.Client(transport=Guarded(Reach.LOOPBACK)) as client:
        fetcher = Fetcher(client, (), Net())
        assert [fetcher.size(url) for _ in range(3)] == [Measure(1000)] * 3
    assert keepalive.connections == 1


def served(server: Counted) -> tuple[httpx2.Client, str]:
    guarded = Guarded(Reach.LOOPBACK)
    return httpx2.Client(
        transport=guarded
    ), f"http://127.0.0.1:{server.server_address[1]}"


def test_small_replies_keep_the_connection(keepalive: Counted) -> None:
    client, base = served(keepalive)
    with client:
        fetcher = Fetcher(client, (), Net(), sleep=lambda _: None)
        assert fetcher.json(f"{base}/moved") == {"ok": True}
        with pytest.raises(StacError):
            _ = fetcher.json(f"{base}/missing")
        assert fetcher.json(f"{base}/busy") == {"ok": True}
        assert fetcher.json(f"{base}/doc") == {"ok": True}
    assert keepalive.connections == 1


def test_requests_are_counted_by_host_and_status_class(keepalive: Counted) -> None:
    tally = Tally()
    base = f"http://127.0.0.1:{keepalive.server_address[1]}"
    guarded = Guarded(Reach.LOOPBACK, tally=tally)
    with httpx2.Client(transport=guarded) as client:
        fetcher = Fetcher(client, (), Net(), sleep=lambda _: None)
        for path in ("/moved", "/busy", "/doc"):
            _ = fetcher.json(f"{base}{path}")
        with pytest.raises(StacError):
            _ = fetcher.json(f"{base}/missing")
    counts = json.loads(tally.json())["hosts"]["127.0.0.1"]
    received = counts.pop("received_bytes")
    assert counts == {
        "connections": 1,
        "requests": 6,
        "1xx": 0,
        "2xx": 3,
        "3xx": 1,
        "4xx": 1,
        "5xx": 1,
        "failed": 0,
    }
    assert received > len(b'{"ok": true}') * 3


def test_a_request_without_reply_counts_as_failed() -> None:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    tally = Tally()
    guarded = Guarded(Reach.LOOPBACK, tally=tally)
    with httpx2.Client(transport=guarded) as client, pytest.raises(httpx2.ConnectError):
        _ = client.get(f"http://127.0.0.1:{port}/")
    counts = json.loads(tally.json())["hosts"]["127.0.0.1"]
    assert (counts["requests"], counts["failed"], counts["connections"]) == (1, 1, 0)


def test_a_request_that_the_guard_refuses_counts_as_failed(local: int) -> None:
    tally = Tally()
    guarded = Guarded(Reach.PRIVATE, tally=tally)
    with httpx2.Client(transport=guarded) as client, pytest.raises(StacError):
        _ = client.get(f"http://127.0.0.1:{local}/")
    counts = json.loads(tally.json())["hosts"]["127.0.0.1"]
    assert (counts["requests"], counts["failed"], counts["connections"]) == (1, 1, 0)


def test_one_byte_size_reads_keep_the_connection(keepalive: Counted) -> None:
    client, base = served(keepalive)
    with client:
        fetcher = Fetcher(client, (), Net())
        assert [fetcher.size(f"{base}/unsized.tif").size for _ in range(3)] == [
            1000
        ] * 3
    assert keepalive.connections == 1


def test_a_large_error_body_is_not_read(keepalive: Counted) -> None:
    client, base = served(keepalive)
    with client:
        fetcher = Fetcher(client, (), Net())
        with pytest.raises(StacError):
            _ = fetcher.json(f"{base}/huge")
        assert fetcher.json(f"{base}/doc") == {"ok": True}
    assert keepalive.connections == 2


def test_a_private_provider_does_not_reach_loopback(local: int) -> None:
    with httpx2.Client(transport=Guarded(Reach.PRIVATE)) as client:
        with pytest.raises(StacError) as err:
            client.get(f"http://127.0.0.1:{local}/")
        assert err.value.code == EACCES
        with pytest.raises(StacError):
            client.get(f"http://localhost:{local}/")


def test_a_loopback_provider_reaches_loopback(local: int) -> None:
    with httpx2.Client(transport=Guarded(Reach.LOOPBACK)) as client:
        assert client.get(f"http://127.0.0.1:{local}/").content == b"ok"


@pytest.mark.parametrize("url", ["http://8.8.8.8/", "ftp://8.8.8.8/x"])
def test_a_public_provider_refuses_other_schemes_before_connecting(url: str) -> None:
    tally = Tally()
    with httpx2.Client(transport=Guarded(Reach.PUBLIC, tally=tally)) as client:
        with pytest.raises(StacError) as err:
            client.get(url)
        assert err.value.code == EACCES
    assert json.loads(tally.json())["hosts"]["8.8.8.8"]["connections"] == 0


class Reached(Exception):
    """The address that a guard connected to."""


def dialed(_: object, host: str, *__: object) -> httpcore2.NetworkStream:
    raise Reached(host)


@pytest.mark.parametrize(
    ("allowed", "found"),
    [
        ({Reach.PUBLIC}, None),
        ({Reach.PUBLIC, Reach.PRIVATE}, "10.0.0.1"),
        ({Reach.PRIVATE, Reach.LOOPBACK}, "10.0.0.1"),
        ({Reach.LOOPBACK}, "127.0.0.1"),
    ],
)
def test_guard_connects_to_the_first_address_of_an_allowed_category(
    monkeypatch: pytest.MonkeyPatch, allowed: set[Reach], found: str | None
) -> None:
    infos = [
        (0, 0, 0, "", (a, 80)) for a in ("169.254.169.254", "10.0.0.1", "127.0.0.1")
    ]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *_, **__: infos)
    monkeypatch.setattr(httpcore2.SyncBackend, "connect_tcp", dialed)
    guard = Guard(frozenset(allowed))
    if found is None:
        with pytest.raises(StacError) as err:
            guard.connect_tcp("mixed.example", 80)
        assert err.value.code == EACCES
        return
    with pytest.raises(Reached) as reached:
        guard.connect_tcp("mixed.example", 80)
    assert str(reached.value) == found


def test_guard_turns_an_unresolved_name_into_a_connect_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unresolved(*_: object, **__: object) -> list[object]:
        raise socket.gaierror(socket.EAI_NONAME, "not known")

    monkeypatch.setattr(socket, "getaddrinfo", unresolved)
    with (
        httpx2.Client(transport=Guarded(Reach.LOOPBACK)) as client,
        pytest.raises(httpx2.ConnectError, match="nowhere.invalid"),
    ):
        client.get("http://nowhere.invalid/")


def test_redact_hides_values_and_userinfo() -> None:
    url = "https://u:p@h.example/a/b.tif?se=2024&sig=abc%2F&flag#frag"
    assert redact(url) == "https://h.example/a/b.tif?se=REDACTED&sig=REDACTED&flag"
    assert bare(url) == "https://h.example/a/b.tif"


def test_window_header_and_bounds() -> None:
    assert Window(0, 1).header() == "bytes=0-0"
    assert Window(10, 20).header() == "bytes=10-19"
    with pytest.raises(ValueError, match="empty"):
        Window(5, 5)
    with pytest.raises(ValueError, match="empty"):
        Window(-1, 5)


NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    ("attempt", "after", "expected"),
    [
        (1, None, 0.5),
        (3, None, 2.0),
        (20, None, 60.0),
        (1, "7", 8.0),
        (1, "0", 1.0),
        (1, "60", 61.0),
        (1, "61", None),
        (1, "Thu, 01 Jan 2026 00:00:30 GMT", 31.0),
        (1, "Thu, 01 Jan 2026 00:05:00 GMT", None),
        (1, "Wed, 31 Dec 2025 00:00:00 GMT", 1.0),
        (2, "soon", 1.0),
    ],
)
def test_retry_wait(attempt: int, after: str | None, expected: float | None) -> None:
    assert wait(attempt, after, limit=60, now=NOW) == expected


@pytest.mark.parametrize(
    "url", ["http://[x/a?k=v", "https://a＃b/", "https://a:99999/x"]
)
def test_unparsable_urls_are_shown_without_parts(url: str) -> None:
    assert redact(url) == bare(url) == "(invalid URL)"


def test_each_provider_category_fetches_through_its_own_client(
    keepalive: Counted, tmp_path: Path
) -> None:
    client, base = served(keepalive)
    public = httpx2.Client(transport=Guarded(Reach.PUBLIC))
    with client, public, ExitStack() as stack:
        clients = {Reach.PUBLIC: public, Reach.LOOPBACK: client}
        fetchers, _ = data(clients, (), Config(), tmp_path, stack, tally=Tally())
        assert fetchers[Reach.LOOPBACK].json(f"{base}/doc") == {"ok": True}
        with pytest.raises(StacError) as err:
            _ = fetchers[Reach.PUBLIC].json(f"{base}/doc")
        assert err.value.code == EACCES
