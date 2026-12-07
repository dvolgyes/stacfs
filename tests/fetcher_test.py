"""The Fetcher: response checks, retries, redirects, credentials (§8.2, §9)."""

import io
from collections.abc import Callable
from dataclasses import dataclass, field
from errno import EACCES, EIO, ENOENT

import httpx2
import pytest

from stacfs.auth.credential import Credential
from stacfs.auth.header import Header
from stacfs.auth.signed import Signed
from stacfs.config.net import Net
from stacfs.errors import StacError
from stacfs.net.fetcher import Fetcher
from stacfs.net.measure import Measure
from stacfs.net.window import Window

Handler = Callable[[httpx2.Request], httpx2.Response]
A = "https://a.example"


@dataclass
class Server:
    handler: Handler
    seen: list[httpx2.Request] = field(default_factory=list)

    def __call__(self, req: httpx2.Request) -> httpx2.Response:
        self.seen.append(req)
        return self.handler(req)


def fetcher(
    handler: Handler,
    creds: tuple[Credential, ...] = (),
    net: Net | None = None,
    sleeps: list[float] | None = None,
) -> tuple[Fetcher, Server]:
    server = Server(handler)
    client = httpx2.Client(transport=httpx2.MockTransport(server))
    pause = (sleeps if sleeps is not None else []).append
    return Fetcher(client, creds, net or Net(), sleep=pause), server


def reply(
    status: int = 200,
    *,
    json: object = None,
    content: bytes | None = None,
    text: str | None = None,
    headers: dict[str, str] | None = None,
) -> Handler:
    return lambda _: httpx2.Response(
        status, json=json, content=content, text=text, headers=headers
    )


def error(f: Callable[[], object]) -> StacError:
    with pytest.raises(StacError) as err:
        f()
    return err.value


def test_json_get_and_post() -> None:
    f, server = fetcher(reply(json={"a": 1}))
    assert f.json(f"{A}/x") == {"a": 1}
    assert f.json(f"{A}/search", payload={"limit": 2}) == {"a": 1}
    assert server.seen[1].method == "POST"
    assert server.seen[1].content == b'{"limit":2}'


@pytest.mark.parametrize(
    ("handler", "code"),
    [
        (reply(json=[1]), EIO),
        (reply(content=b"{nope"), EIO),
        (reply(content=b'{"a": NaN}'), EIO),
        (reply(text="<html></html>", headers={"content-type": "text/html"}), EIO),
        (reply(404), ENOENT),
        (reply(410), ENOENT),
        (reply(403), EACCES),
        (reply(401), EACCES),
        (reply(202), EIO),
        (reply(400), EIO),
    ],
)
def test_json_failures(handler: Handler, code: int) -> None:
    f, _ = fetcher(handler)
    assert error(lambda: f.json(f"{A}/x")).code == code


def test_json_size_limit_declared_and_streamed() -> None:
    f, _ = fetcher(reply(json={"a": "x" * 100}), net=Net(json_bytes=50))
    assert "larger than 50" in error(lambda: f.json(f"{A}/x")).message

    def chunked(_: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(200, content=iter([b'{"a": "', b"x" * 60, b'"}']))

    f, _ = fetcher(chunked, net=Net(json_bytes=50))
    assert error(lambda: f.json(f"{A}/x")).code == EIO


def sequence(*replies: httpx2.Response) -> Handler:
    items = list(replies)
    return lambda _: items.pop(0)


def test_retries_with_backoff() -> None:
    sleeps: list[float] = []
    f, _ = fetcher(
        sequence(
            httpx2.Response(503), httpx2.Response(429), httpx2.Response(200, json={})
        ),
        sleeps=sleeps,
    )
    assert not f.json(f"{A}/x")
    assert sleeps == [0.5, 1.0]


def test_retry_after_is_honored_and_long_waits_fail_at_once() -> None:
    sleeps: list[float] = []
    f, _ = fetcher(
        sequence(
            httpx2.Response(503, headers={"retry-after": "3"}),
            httpx2.Response(200, json={}),
        ),
        sleeps=sleeps,
    )
    f.json(f"{A}/x")
    assert sleeps == [4.0]
    f, server = fetcher(reply(429, headers={"retry-after": "3600"}), sleeps=sleeps)
    assert "HTTP 429" in error(lambda: f.json(f"{A}/x")).message
    assert len(server.seen) == 1


def test_retries_exhausted() -> None:
    f, server = fetcher(reply(500), net=Net(retries=2))
    assert error(lambda: f.json(f"{A}/x")).code == EIO
    assert len(server.seen) == 3


def test_other_statuses_are_not_retried() -> None:
    f, server = fetcher(reply(400))
    error(lambda: f.json(f"{A}/x"))
    assert len(server.seen) == 1


def test_transport_errors_retry_and_hide_the_url_query() -> None:
    def down(req: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError(f"cannot reach {req.url}", request=req)

    f, server = fetcher(down, net=Net(retries=1))
    err = error(lambda: f.json(f"{A}/x?sig=SECRET"))
    assert err.code == EIO
    assert "SECRET" not in err.message
    assert err.__cause__ is None
    assert err.__suppress_context__
    assert len(server.seen) == 2


def test_a_retry_is_a_warning_and_each_request_a_debug_line(
    records: list[tuple[str, str]],
) -> None:
    def slow(req: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout(f"no reply from {req.url}", request=req)

    replies = [slow, reply(503), reply(200, json={})]
    f, _ = fetcher(lambda req: replies.pop(0)(req))
    f.json(f"{A}/x?sig=SECRET")
    assert all("SECRET" not in text for _, text in records)
    warned = [text for level, text in records if level == "WARNING"]
    assert len(warned) == 2
    assert "ReadTimeout" in warned[0]
    assert "HTTP 503" in warned[1]
    assert [level for level, text in records if f"GET {A}/x" in text] == [
        "DEBUG",
        "WARNING",
        "WARNING",
    ]
    assert sum(level == "DEBUG" for level, _ in records) == 1


def test_credentials_are_matched_on_each_hop() -> None:
    def hop(req: httpx2.Request) -> httpx2.Response:
        if req.url.host == "a.example":
            return httpx2.Response(302, headers={"location": "https://b.example/y"})
        return httpx2.Response(200, json={})

    creds = (Credential(f"{A}/", Header("X-Key", "v")),)
    f, server = fetcher(hop, creds)
    f.json(f"{A}/x")
    assert server.seen[0].headers["X-Key"] == "v"
    assert "X-Key" not in server.seen[1].headers


def test_too_many_redirects() -> None:
    f, server = fetcher(reply(302, headers={"location": "/again"}))
    assert "too many redirects" in error(lambda: f.json(f"{A}/x")).message
    assert len(server.seen) == 6


def test_see_other_turns_post_into_get() -> None:
    f, server = fetcher(
        sequence(
            httpx2.Response(303, headers={"location": "/result"}),
            httpx2.Response(200, json={}),
        )
    )
    f.json(f"{A}/search", payload={"q": 1})
    assert [r.method for r in server.seen] == ["POST", "GET"]
    assert server.seen[1].content == b""


def test_cross_origin_html_is_a_login_page() -> None:
    def hop(req: httpx2.Request) -> httpx2.Response:
        if req.url.host == "a.example":
            return httpx2.Response(302, headers={"location": "https://login.example/"})
        return httpx2.Response(
            200, text="<html/>", headers={"content-type": "text/html"}
        )

    f, _ = fetcher(hop)
    assert error(lambda: f.read(f"{A}/x.tif", Window(0, 4))).code == EACCES


@dataclass
class Renewing:
    tokens: list[str]

    def sign(self, url: str) -> Signed:
        return Signed(url, (("Authorization", self.tokens[0]),))

    def renew(self) -> bool:
        self.tokens.pop(0)
        return bool(self.tokens)


def test_401_renews_once() -> None:
    def check(req: httpx2.Request) -> httpx2.Response:
        ok = req.headers.get("Authorization") == "new"
        return httpx2.Response(200, json={}) if ok else httpx2.Response(401)

    creds = (Credential(f"{A}/", Renewing(["old", "new"])),)
    f, server = fetcher(check, creds)
    assert not f.json(f"{A}/x")
    assert len(server.seen) == 2
    creds = (Credential(f"{A}/", Renewing(["old", "older", "new"])),)
    f, server = fetcher(check, creds)
    assert error(lambda: f.json(f"{A}/x")).code == EACCES
    assert len(server.seen) == 2


def partial(start: int, stop: int, total: int | str, data: bytes) -> Handler:
    return reply(
        206,
        content=data,
        headers={"content-range": f"bytes {start}-{stop - 1}/{total}"},
    )


def test_read_checks_range_request_headers() -> None:
    f, server = fetcher(partial(10, 14, 100, b"abcd"))
    assert f.read(f"{A}/x", Window(10, 14)) == b"abcd"
    assert server.seen[0].headers["Range"] == "bytes=10-13"
    assert server.seen[0].headers["Accept-Encoding"] == "identity"


def test_read_cut_at_object_end() -> None:
    f, _ = fetcher(partial(98, 100, 100, b"yz"))
    assert f.read(f"{A}/x", Window(98, 110)) == b"yz"


@pytest.mark.parametrize(
    "handler",
    [
        partial(10, 14, 100, b"abc"),
        partial(0, 4, 100, b"abcd"),
        partial(10, 12, 100, b"ab"),
        reply(206, content=b"abcd"),
        reply(206, content=b"abcd", headers={"content-range": "bytes 10-13"}),
        reply(416, headers={"content-range": "bytes */5"}),
        reply(202),
        reply(500),
    ],
)
def test_read_rejects_mismatched_replies(handler: Handler) -> None:
    f, _ = fetcher(handler, net=Net(retries=0))
    assert error(lambda: f.read(f"{A}/x", Window(10, 14))).code == EIO


@pytest.mark.parametrize("handler", [reply(200, content=b"all"), reply(416)])
def test_read_selects_spool(handler: Handler) -> None:
    f, _ = fetcher(handler)
    assert f.read(f"{A}/x", Window(10, 14)) is None


def test_size_from_head_then_from_range() -> None:
    f, _ = fetcher(reply(200, headers={"content-length": "123"}))
    assert f.size(f"{A}/x") == Measure(123)

    def no_head(req: httpx2.Request) -> httpx2.Response:
        if req.method == "HEAD":
            return httpx2.Response(405)
        return httpx2.Response(
            206, content=b"a", headers={"content-range": "bytes 0-0/77"}
        )

    f, _ = fetcher(no_head)
    assert f.size(f"{A}/x") == Measure(77)
    f, _ = fetcher(reply(404))
    assert error(lambda: f.size(f"{A}/x")).code == ENOENT


def unranged(plain: int, ranged: int = 502) -> Handler:
    def handle(req: httpx2.Request) -> httpx2.Response:
        if req.method == "HEAD":
            return httpx2.Response(405)
        if "range" in req.headers:
            return httpx2.Response(ranged)
        return httpx2.Response(plain, content=b"x" * 500)

    return handle


def test_a_failed_range_probe_falls_back_to_a_plain_get() -> None:
    f, server = fetcher(unranged(200))
    assert f.size(f"{A}/x") == Measure(500, ranged=False)
    assert "range" not in server.seen[-1].headers


@pytest.mark.parametrize(
    ("plain", "ranged", "code", "plain_sent"),
    [(503, 502, EIO, True), (200, 403, EACCES, False)],
)
def test_no_fallback_without_a_working_plain_get(
    plain: int, ranged: int, code: int, plain_sent: bool
) -> None:
    f, server = fetcher(unranged(plain, ranged))
    assert error(lambda: f.size(f"{A}/x")).code == code
    gets = [r for r in server.seen if r.method == "GET"]
    assert any("range" not in r.headers for r in gets) == plain_sent


def test_size_zero_is_unknown() -> None:
    f, _ = fetcher(reply(200, headers={"content-length": "0"}))
    assert f.size(f"{A}/x") == Measure(None)


def test_download_and_limit() -> None:
    f, _ = fetcher(reply(200, content=b"0123456789"))
    sink = io.BytesIO()
    assert f.download(f"{A}/x", sink.write, 10) == 10
    assert sink.getvalue() == b"0123456789"
    assert error(lambda: f.download(f"{A}/x", io.BytesIO().write, 9)).code == EIO


def test_disallowed_scheme() -> None:
    f, server = fetcher(reply(200, json={}))
    for url in ("file:///etc/passwd", "ftp://a.example/x", "az://c/x"):
        assert error(lambda u=url: f.json(u)).code == EACCES
    assert not server.seen


def test_redirect_to_file_url_is_refused() -> None:
    f, _ = fetcher(reply(302, headers={"location": "file:///etc/passwd"}))
    assert error(lambda: f.json(f"{A}/x")).code == EACCES


def s3(req: httpx2.Request) -> httpx2.Response:
    if req.method == "HEAD":
        return httpx2.Response(403, headers={"x-amz-bucket-region": "af-south-1"})
    return httpx2.Response(200, json={"url": str(req.url)})


def test_anonymous_s3_uses_the_bucket_region() -> None:
    f, server = fetcher(s3)
    assert f.json("s3://deafrica-stac/a b.json") == {
        "url": "https://deafrica-stac.s3.af-south-1.amazonaws.com/a%20b.json"
    }
    assert f.json("s3://my.dotted.bucket/k.json") == {
        "url": "https://s3.af-south-1.amazonaws.com/my.dotted.bucket/k.json"
    }
    f.json("s3://deafrica-stac/other.json")
    assert [r.method for r in server.seen].count("HEAD") == 2


def test_an_s3_listing_keeps_its_query() -> None:
    f, _ = fetcher(s3)
    assert f.json("s3://deafrica-stac/?list-type=2&prefix=a%20b/") == {
        "url": "https://deafrica-stac.s3.af-south-1.amazonaws.com/?list-type=2&prefix=a%20b/"
    }


@pytest.mark.parametrize("url", ["s3://Bad_Bucket/x", "s3://a..b/x", "gs://-x/y"])
def test_invalid_buckets(url: str) -> None:
    f, _ = fetcher(s3)
    assert error(lambda: f.json(url)).code == EACCES


def test_invalid_region_header() -> None:
    f, _ = fetcher(reply(200, headers={"x-amz-bucket-region": "evil.example/x"}))
    assert error(lambda: f.json("s3://bucket/x")).code == EIO


def test_unanswered_region_lookup_is_eio() -> None:
    def down(req: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError(str(req.url))

    f, _ = fetcher(down)
    assert error(lambda: f.json("s3://bucket/x")).code == EIO


def test_gs_maps_to_public_endpoint() -> None:
    f, server = fetcher(reply(200, json={}))
    f.json("gs://gcp-public-data/x.json")
    assert (
        str(server.seen[0].url)
        == "https://storage.googleapis.com/gcp-public-data/x.json"
    )


def test_storage_credentials_relay_to_fsspec() -> None:
    import fsspec

    from stacfs.auth.storage import Storage

    fs = fsspec.filesystem("memory")
    fs.pipe("/relay/doc.json", b'{"a": 1}')
    fs.pipe("/relay/data.bin", b"0123456789")
    f, server = fetcher(reply(500), (Credential("memory://relay/", Storage({})),))
    assert f.json("memory://relay/doc.json") == {"a": 1}
    assert f.read("memory://relay/data.bin", Window(2, 5)) == b"234"
    assert f.size("memory://relay/data.bin") == Measure(10)
    sink = io.BytesIO()
    assert f.download("memory://relay/data.bin", sink.write, 10) == 10
    assert (
        error(lambda: f.download("memory://relay/data.bin", io.BytesIO().write, 9)).code
        == EIO
    )
    assert error(lambda: f.json("memory://relay/missing.json")).code == ENOENT
    assert not server.seen


def test_storage_window_download_pours_the_window() -> None:
    import fsspec

    from stacfs.auth.storage import Storage

    fsspec.filesystem("memory").pipe("/window/data.bin", b"0123456789")
    f, server = fetcher(reply(500), (Credential("memory://window/", Storage({})),))
    sink = io.BytesIO()
    url = "memory://window/data.bin"
    assert f.download(url, sink.write, 9, window=Window(2, 5)) == 3
    assert sink.getvalue() == b"234"
    assert (
        error(lambda: f.download(url, sink.write, 2, window=Window(2, 5))).code == EIO
    )
    assert not server.seen


@pytest.mark.parametrize("location", ["http://[x/", "https://a:99999/x"])
def test_unparsable_redirect_is_refused(location: str) -> None:
    f, _ = fetcher(reply(302, headers={"location": location}))
    assert error(lambda: f.json(f"{A}/x")).code == EACCES


class Taking(io.BytesIO):
    """Accepts ``most`` bytes in total, then accepts no more."""

    most: int

    def __init__(self, most: int) -> None:
        super().__init__()
        self.most = most

    def write(self, data: object) -> int:
        assert isinstance(data, bytes)
        room = max(0, self.most - self.tell())
        return super().write(data[:room])


def chunked(start: int, total: int, *chunks: bytes) -> Handler:
    stop = start + sum(map(len, chunks)) - 1
    return lambda _: httpx2.Response(
        206,
        content=iter(chunks),
        headers={"content-range": f"bytes {start}-{stop}/{total}"},
    )


def test_download_of_a_window_streams_a_closed_range() -> None:
    f, server = fetcher(chunked(10, 100, b"ab", b"cd"))
    sink = io.BytesIO()
    assert f.download(f"{A}/x", sink.write, 4, window=Window(10, 14)) == 4
    assert sink.getvalue() == b"abcd"
    assert server.seen[0].headers["Range"] == "bytes=10-13"


def test_a_sink_that_takes_less_ends_the_stream() -> None:
    f, _ = fetcher(chunked(10, 100, b"ab", b"cd", b"ef"))
    sink = Taking(3)
    assert f.download(f"{A}/x", sink.write, 6, window=Window(10, 16)) == 3
    assert sink.getvalue() == b"abc"


@pytest.mark.parametrize(
    "handler",
    [
        reply(200, content=b"all"),
        chunked(11, 100, b"bcd"),
        reply(206, content=b"abcd"),
        reply(416),
        chunked(10, 100, b"abcde"),
    ],
)
def test_download_of_a_window_needs_a_matching_206(handler: Handler) -> None:
    f, _ = fetcher(handler, net=Net(retries=0))
    window = Window(10, 14)
    assert (
        error(lambda: f.download(f"{A}/x", io.BytesIO().write, 4, window=window)).code
        == EIO
    )
