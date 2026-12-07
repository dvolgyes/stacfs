"""Credentials: prefix matching, SAS tokens, CDSE login, account sources (§9.2)."""

from collections.abc import Callable
from errno import EACCES, EIO
from urllib.parse import parse_qs

import httpx2
import pytest

from stacfs.auth.account import Account
from stacfs.auth.cdse import UNSET, Cdse
from stacfs.auth.credential import Credential
from stacfs.auth.header import Header
from stacfs.auth.prefix import select
from stacfs.auth.sas import Sas
from stacfs.auth.sources import PASSWORD, USER, account
from stacfs.config.net import Net
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.net.sender import Sender

Handler = Callable[[httpx2.Request], httpx2.Response]


def client(handler: Handler) -> httpx2.Client:
    return httpx2.Client(transport=httpx2.MockTransport(handler))


def sender(handler: Handler, sleeps: list[float] | None = None) -> Sender:
    return Sender(client(handler), Net(), (sleeps if sleeps is not None else []).append)


def cred(match: str, *, insecure: bool = False) -> Credential:
    return Credential(match, Header("X", match), insecure)


CREDS = (
    cred("https://a.example/stac/"),
    cred("https://a.example/stac/private/"),
    cred("https://*.blob.core.windows.net/"),
    cred("http://plain.example/"),
    cred("http://open.example/", insecure=True),
    cred("https://port.example:8443/"),
)


@pytest.mark.parametrize(
    ("url", "match"),
    [
        ("https://a.example/stac/x.json", "https://a.example/stac/"),
        ("https://a.example/stac", "https://a.example/stac/"),
        ("https://a.example/stac/private/x", "https://a.example/stac/private/"),
        ("https://a.example/stacked/x", None),
        ("https://A.EXAMPLE/stac/x", "https://a.example/stac/"),
        ("https://a.example:443/stac/x", "https://a.example/stac/"),
        ("https://a.example:444/stac/x", None),
        ("http://a.example/stac/x", None),
        ("https://acct.blob.core.windows.net/c/x", "https://*.blob.core.windows.net/"),
        ("https://evilblob.core.windows.net/c/x", None),
        ("https://blob.core.windows.net/c/x", None),
        ("http://plain.example/x", None),
        ("http://open.example/x", "http://open.example/"),
        ("https://port.example:8443/x", "https://port.example:8443/"),
        ("https://port.example/x", None),
    ],
)
def test_select(url: str, match: str | None) -> None:
    found = select(CREDS, url)
    assert (found.match if found else None) == match


def test_wildcard_needs_https() -> None:
    assert (
        select((cred("http://*.example/", insecure=True),), "http://a.example/") is None
    )


BLOB = "https://acct.blob.core.windows.net/cont/a/b.tif"


def sas_server(
    calls: list[httpx2.Request], expiry: str = "2026-01-01T01:00:00Z"
) -> Sender:
    def handle(req: httpx2.Request) -> httpx2.Response:
        calls.append(req)
        return httpx2.Response(
            200, json={"token": f"se=x&sig=t{len(calls)}", "msft:expiry": expiry}
        )

    return sender(handle)


T0 = 1767225600.0


def test_sas_signs_and_caches_per_container() -> None:
    calls: list[httpx2.Request] = []
    sas = Sas(sas_server(calls), key="k", clock=lambda: T0)
    assert sas.sign(BLOB).url == f"{BLOB}?se=x&sig=t1"
    assert sas.sign(f"{BLOB}?x=1").url == f"{BLOB}?x=1&se=x&sig=t1"
    assert len(calls) == 1
    assert calls[0].url.path == "/api/sas/v1/token/acct/cont"
    assert calls[0].headers["Ocp-Apim-Subscription-Key"] == "k"
    sas.sign("https://acct.blob.core.windows.net/other/x")
    assert len(calls) == 2


def test_sas_refreshes_before_expiry() -> None:
    calls: list[httpx2.Request] = []
    now = [T0]
    sas = Sas(sas_server(calls), clock=lambda: now[0])
    sas.sign(BLOB)
    now[0] = T0 + 3600 - 301
    sas.sign(BLOB)
    assert len(calls) == 1
    now[0] = T0 + 3600 - 300
    assert sas.sign(BLOB).url.endswith("sig=t2")
    assert "Ocp-Apim-Subscription-Key" not in calls[1].headers


class Jobs(list[Callable[[], None]]):
    """Background jobs that a test runs when it chooses."""

    def __call__(self, job: Callable[[], None]) -> None:
        self.append(job)

    def drain(self) -> None:
        while self:
            self.pop(0)()


def test_sas_renews_in_the_background_from_the_margin() -> None:
    calls: list[httpx2.Request] = []
    now = [T0]
    jobs = Jobs()
    sas = Sas(sas_server(calls), clock=lambda: now[0], run=jobs)
    sas.sign(BLOB)
    now[0] = T0 + 3600 - 300
    assert sas.sign(BLOB).url.endswith("sig=t1")
    assert sas.sign(BLOB).url.endswith("sig=t1")
    assert (len(calls), len(jobs)) == (1, 1)
    jobs.drain()
    assert sas.sign(BLOB).url.endswith("sig=t2")
    assert len(calls) == 2


def test_sas_waits_for_a_token_near_its_expiry() -> None:
    calls: list[httpx2.Request] = []
    now = [T0]
    jobs = Jobs()
    sas = Sas(sas_server(calls), clock=lambda: now[0], run=jobs)
    sas.sign(BLOB)
    now[0] = T0 + 3600 - 30
    assert sas.sign(BLOB).url.endswith("sig=t2")
    assert not jobs


@pytest.mark.parametrize(
    "url",
    [
        f"{BLOB}?sig=already",
        "https://AB.blob.core.windows.net/cont/x",
        "https://acct.blob.core.windows.net/c/x",
        "https://acct.blob.core.windows.net.evil.example/cont/x",
        "https://example.com/cont/x",
    ],
)
def test_sas_leaves_other_urls_unsigned(url: str) -> None:
    calls: list[httpx2.Request] = []
    assert Sas(sas_server(calls)).sign(url).url == url
    assert not calls


@pytest.mark.parametrize(
    "reply",
    [
        httpx2.Response(200, json={"token": "sig=x"}),
        httpx2.Response(
            200, json={"token": "sig=x", "msft:expiry": "2026-01-01T01:00:00"}
        ),
        httpx2.Response(200, json={"token": "sig=x", "msft:expiry": "soon"}),
        httpx2.Response(200, json={"token": "sig=x", "msft:expiry": 1767229200}),
        httpx2.Response(200, text="nope"),
        httpx2.Response(500),
    ],
)
def test_sas_bad_token_response_is_an_error(reply: httpx2.Response) -> None:
    with pytest.raises(StacError) as err:
        Sas(sender(lambda _: reply)).sign(BLOB)
    assert err.value.code == EIO


def test_a_rate_limited_token_request_waits_one_second_past_retry_after() -> None:
    replies = iter(
        [
            httpx2.Response(429, headers={"Retry-After": "5"}),
            httpx2.Response(
                200, json={"token": "se=x&sig=t", "msft:expiry": "2026-01-01T01:00:00Z"}
            ),
        ]
    )
    sleeps: list[float] = []
    sas = Sas(sender(lambda _: next(replies), sleeps), clock=lambda: T0)
    assert sas.sign(BLOB).url == f"{BLOB}?se=x&sig=t"
    assert sleeps == [6.0]


def test_sas_refused_token_is_eacces() -> None:
    with pytest.raises(StacError) as err:
        Sas(sender(lambda _: httpx2.Response(403))).sign(BLOB)
    assert err.value.code == EACCES


SECRET_USER = "sentinel-user-7f3"  # pragma: allowlist secret
SECRET_PASS = "sentinel-pass-9c1"  # pragma: allowlist secret
ACCESS = "sentinel-access-a1"
REFRESH = "sentinel-refresh-b2"  # pragma: allowlist secret


class Idp:
    def __init__(self, *replies: httpx2.Response) -> None:
        self.replies = list(replies)
        self.forms: list[dict[str, list[str]]] = []

    def __call__(self, req: httpx2.Request) -> httpx2.Response:
        self.forms.append(parse_qs(req.content.decode()))
        return self.replies.pop(0)


def ok(n: int = 1, life: int = 1800, renew: int = 3600) -> httpx2.Response:
    return httpx2.Response(
        200,
        json={
            "access_token": f"{ACCESS}{n}",
            "expires_in": life,
            "refresh_token": f"{REFRESH}{n}",
            "refresh_expires_in": renew,
        },
    )


def login(idp: Idp, now: list[float]) -> Cdse:
    return Cdse(client(idp), Account(SECRET_USER, SECRET_PASS), clock=lambda: now[0])


def test_cdse_password_then_refresh_then_password() -> None:
    idp = Idp(ok(1), ok(2), ok(3))
    now = [0.0]
    cdse = login(idp, now)
    assert cdse.sign("u").headers == (("Authorization", f"Bearer {ACCESS}1"),)
    assert cdse.sign("u").headers[0][1].endswith("1")
    now[0] = 1500
    assert cdse.sign("u").headers[0][1].endswith("2")
    now[0] = 1500 + 3600
    assert cdse.sign("u").headers[0][1].endswith("3")
    grants = [f["grant_type"][0] for f in idp.forms]
    assert grants == ["password", "refresh_token", "password"]
    assert idp.forms[0]["client_id"] == ["cdse-public"]
    assert idp.forms[1]["refresh_token"] == [f"{REFRESH}1"]


def test_cdse_failed_refresh_logs_in_again() -> None:
    idp = Idp(ok(1), httpx2.Response(400, json={"error": "invalid_grant"}), ok(2))
    now = [0.0]
    cdse = login(idp, now)
    cdse.sign("u")
    now[0] = 1600
    assert cdse.sign("u").headers[0][1].endswith("2")


def test_cdse_wrong_password_disables_login() -> None:
    idp = Idp(
        httpx2.Response(
            401, json={"error": "invalid_grant", "error_description": SECRET_PASS}
        )
    )
    cdse = login(idp, [0.0])
    for _ in range(3):
        with pytest.raises(StacError) as err:
            cdse.sign("u")
        assert err.value.code == EACCES
        assert "invalid_grant" in err.value.message
        assert SECRET_PASS not in err.value.message
    assert len(idp.forms) == 1
    assert not cdse.renew()


def test_cdse_renew_after_401_gets_new_token() -> None:
    idp = Idp(ok(1), ok(2))
    cdse = login(idp, [0.0])
    cdse.sign("u")
    assert cdse.renew()
    assert cdse.sign("u").headers[0][1].endswith("2")
    assert idp.forms[1]["grant_type"] == ["refresh_token"]


def test_cdse_refreshes_in_the_background_from_the_margin() -> None:
    idp = Idp(ok(1), ok(2))
    now = [0.0]
    jobs = Jobs()
    cdse = Cdse(
        client(idp), Account(SECRET_USER, SECRET_PASS), clock=lambda: now[0], run=jobs
    )
    cdse.sign("u")
    now[0] = 1500
    assert cdse.sign("u").headers[0][1].endswith("1")
    assert len(jobs) == 1
    jobs.drain()
    assert cdse.sign("u").headers[0][1].endswith("2")
    assert [f["grant_type"][0] for f in idp.forms] == ["password", "refresh_token"]


def test_cdse_refused_background_refresh_keeps_the_token() -> None:
    refused = httpx2.Response(400, json={"error": "invalid_grant"})
    idp = Idp(ok(1), refused, ok(2))
    now = [0.0]
    jobs = Jobs()
    cdse = Cdse(
        client(idp), Account(SECRET_USER, SECRET_PASS), clock=lambda: now[0], run=jobs
    )
    cdse.sign("u")
    now[0] = 1500
    cdse.sign("u")
    jobs.drain()
    assert cdse.sign("u").headers[0][1].endswith("1")
    now[0] = 1780
    assert cdse.sign("u").headers[0][1].endswith("2")
    grants = [f["grant_type"][0] for f in idp.forms]
    assert grants == ["password", "refresh_token", "password"]


def test_cdse_without_account() -> None:
    cdse = Cdse(client(Idp()), None)
    with pytest.raises(StacError) as err:
        cdse.sign("u")
    assert (err.value.code, err.value.message) == (EACCES, UNSET)


@pytest.mark.parametrize(
    "reply",
    [httpx2.Response(503), httpx2.Response(200, json={"access_token": "x"})],
)
def test_cdse_server_failure_is_eio_and_retried(reply: httpx2.Response) -> None:
    idp = Idp(reply, ok(1))
    cdse = login(idp, [0.0])
    with pytest.raises(StacError) as err:
        cdse.sign("u")
    assert err.value.code == EIO
    assert cdse.sign("u").headers[0][1].endswith("1")


def test_cdse_unreachable_server_is_eio_without_secrets() -> None:
    def down(req: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError(f"refused: {req.content.decode()}")

    cdse = Cdse(client(down), Account(SECRET_USER, SECRET_PASS))
    with pytest.raises(StacError) as err:
        cdse.sign("u")
    assert err.value.code == EIO
    assert SECRET_PASS not in err.value.message
    assert SECRET_USER not in err.value.message
    assert err.value.__cause__ is None
    assert err.value.__suppress_context__


def test_cdse_secrets_never_in_repr_or_errors() -> None:
    idp = Idp(ok(1))
    cdse = login(idp, [0.0])
    cdse.sign("u")
    text = repr(Account(SECRET_USER, SECRET_PASS)) + repr(cdse._state)
    for secret in (SECRET_USER, SECRET_PASS, ACCESS, REFRESH):
        assert secret not in text


def src(user: str | None = None, pw: str | None = None) -> dict[str, str | None]:
    return {k: v for k, v in ((USER, user), (PASSWORD, pw)) if v is not None}


@pytest.mark.parametrize(
    ("user", "password", "sources", "expected"),
    [
        ("u", "p", (src("eu", "ep"),), ("u", "p")),
        (None, "p", (src("eu", "ep"),), ("eu", "p")),
        (None, None, (src(""), src("local"), src("env", "dp")), ("local", "dp")),
        (None, None, (src(), src(), src()), None),
        (None, None, ({USER: None},), None),
    ],
)
def test_account_precedence(
    user: str | None,
    password: str | None,
    sources: tuple[dict[str, str | None], ...],
    expected: tuple[str, str] | None,
) -> None:
    found = account(user, password, sources)
    assert not isinstance(found, Invalid)
    assert (None if found is None else (found.user, found.password)) == expected


@pytest.mark.parametrize(
    ("user", "password", "missing"),
    [("u", None, PASSWORD), (None, "p", USER)],
)
def test_account_half_configured(
    user: str | None, password: str | None, missing: str
) -> None:
    found = account(user, password, ({},))
    assert isinstance(found, Invalid)
    assert missing in found.reason


def test_header_credential() -> None:
    signed = Header("X-API-Key", "v").sign("https://a/")
    assert signed.headers == (("X-API-Key", "v"),)
    assert not Header("X", "v").renew()
    assert signed.url == "https://a/"
