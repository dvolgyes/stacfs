"""The config file: settings, credentials, providers, substitution (§9.2, §13)."""

import json

import pytest

from stacfs.auth.header import Header
from stacfs.auth.storage import Storage
from stacfs.config.entry import Entry
from stacfs.config.load import load
from stacfs.config.mapped import Mapped
from stacfs.config.model import Config
from stacfs.config.pc import Pc
from stacfs.config.view import view
from stacfs.invalid import Invalid

SECRET = "sentinel-key-4d2"  # pragma: allowlist secret
ENV = {"KEY": SECRET, "PCKEY": "pc-sentinel"}


def ok(text: str) -> Config:
    found = load(text, ENV)
    assert isinstance(found, Config), found
    return found


def refused(text: str) -> str:
    found = load(text, ENV)
    assert isinstance(found, Invalid)
    return found.reason


def test_empty_config_is_the_defaults() -> None:
    assert ok("") == Config()
    assert ok("{}") == Config()


def test_settings() -> None:
    cfg = ok(
        "max_json_bytes: 1000\nmax_retries: 0\ntimeout_seconds: 5\n"
        "item_ttl_seconds: 10\nmax_listed_pages: 9999\nblock_cache_bytes: 65536\n"
        "zip_idle_seconds: 60\nstatic_scan_limit: 7\nfailure_ttl_seconds: 5"
    )
    assert (cfg.net.json_bytes, cfg.net.retries, cfg.net.timeout) == (1000, 0, 5.0)
    assert isinstance(cfg.net.timeout, float)
    limits = cfg.limits
    assert limits.lifetimes.item == 10.0
    assert limits.search.pages == 9999
    assert limits.search.scan == 7
    assert limits.cache.blocks == 65536
    assert limits.zips.idle == 60.0
    assert limits.lifetimes.meta == 300.0
    assert limits.lifetimes.failure == 5.0
    assert limits.search.columns == ("eo:cloud_cover", "platform", "gsd", "proj:code")


@pytest.mark.parametrize(
    ("text", "columns"),
    [
        ("tsv_columns: [platform, 'sat:orbit_state']", ("platform", "sat:orbit_state")),
        ("tsv_columns: []", ()),
    ],
)
def test_tsv_columns(text: str, columns: tuple[str, ...]) -> None:
    cfg = ok(text)
    assert cfg.limits.search.columns == columns
    shown = json.loads(json.dumps(view(cfg)))
    assert shown["limits"]["search"]["columns"] == list(columns)


@pytest.mark.parametrize(
    "value",
    [
        "platform",
        "[1]",
        "['']",
        "[a, a]",
        '["a\\tb"]',
        '["a\\nb"]',
        f"[{', '.join(f'c{i}' for i in range(33))}]",
        f"[{'x' * 257}]",
    ],
)
def test_refused_tsv_columns(value: str) -> None:
    assert refused(f"tsv_columns: {value}").startswith("config: tsv_columns ")


@pytest.mark.parametrize(
    "text",
    [
        "max_json_bytes: 0",
        "max_json_bytes: 1.5",
        "max_json_bytes: true",
        "max_json_bytes: '5'",
        "max_retries: -1",
        "max_redirects: -1",
        "spool_bytes: 0",
        "meta_ttl_seconds: 0",
        "zip_jump_bytes: 0",
        "zip_idle_seconds: 0",
        "max_listed_pages: 10000",
        "max_jsn_bytes: 5",
        "[1, 2]",
        "a: [",
        "credentials: {}",
        "providers: {}",
        "allow_private_hosts: [1]",
        "allow_private_hosts: x",
    ],
)
def test_refused_documents(text: str) -> None:
    assert refused(text).startswith("config:")


def test_credentials_with_substitution() -> None:
    cfg = ok(
        """
credentials:
  - match: https://a.example/stac/
    auth: {type: header, header: X-API-Key, value: '${KEY}'}
  - match: https://*.blob.core.windows.net/
    auth: {type: planetary_computer, subscription_key: '${PCKEY}'}
  - match: https://pc.example/
    auth: {type: planetary_computer}
  - match: s3://bucket/stac/
    auth: {type: aws_profile, profile: reader}
  - match: gs://bucket/
    auth: {type: storage, options: {token: anon}}
  - match: http://plain.example/
    auth: {type: header, header: X, value: v}
    allow_insecure: true
"""
    )
    assert cfg.credentials == (
        Entry("https://a.example/stac/", Header("X-API-Key", SECRET)),
        Entry("https://*.blob.core.windows.net/", Pc("pc-sentinel")),
        Entry("https://pc.example/", Pc()),
        Entry("s3://bucket/stac/", Storage({"profile": "reader"})),
        Entry("gs://bucket/", Storage({"token": "anon"})),
        Entry("http://plain.example/", Header("X", "v"), insecure=True),
    )
    text = repr(cfg)
    assert SECRET not in text
    assert "pc-sentinel" not in text
    assert "reader" not in text


@pytest.mark.parametrize(
    "entry",
    [
        "{match: 'https://a/', auth: {type: header, header: X}}",
        "{match: 'https://a/', auth: {type: unknown}}",
        "{match: 'https://a/', auth: {type: planetary_computer, subscription_key: 5}}",
        "{match: 'https://a/'}",
        "{match: 'gs://b/', auth: {type: storage, options: x}}",
        "{match: 'a.example/', auth: {type: planetary_computer}}",
        "{match: 'file:///x/', auth: {type: planetary_computer}}",
        "{match: 'https://a/', auth: {type: planetary_computer}, allow_insecure: 1}",
        "{match: 'https://a/', auth: {type: planetary_computer}, extra: 1}",
    ],
)
def test_refused_credentials(entry: str) -> None:
    assert "credentials[0]" in refused(f"credentials: [{entry}]")


def test_missing_variable_is_named_without_values() -> None:
    reason = refused(
        "credentials: [{match: 'https://a/', auth: {type: header, header: X, value: '${NOPE}'}}]"
    )
    assert "NOPE" in reason


def test_yaml_error_does_not_quote_the_document() -> None:
    reason = refused(f"credentials: [{{value: {SECRET}")
    assert SECRET not in reason
    assert "line" in reason


def test_providers() -> None:
    cfg = ok("providers: [{name: usgs, target: 'https://stac.example/api'}]")
    assert cfg.providers == (Mapped("usgs", "https://stac.example/api"),)


def test_allow_private_hosts_is_refused_with_its_replacement() -> None:
    reason = refused("allow_private_hosts: [stac.internal]")
    assert "allow_private_hosts was removed" in reason
    assert "root" in reason


@pytest.mark.parametrize(
    "item",
    [
        "{name: .x, target: t}",
        "{name: '@x', target: t}",
        "{name: 'a/b', target: t}",
        "{name: x}",
        "{name: 1, target: t}",
        "{name: x, target: ''}",
        "{name: '', target: t}",
        "{name: llms.txt, target: t}",
    ],
)
def test_refused_providers(item: str) -> None:
    assert refused(f"providers: [{item}]")


def test_view_hides_secrets_and_is_json() -> None:
    cfg = ok(
        f"""
credentials:
  - match: https://a.example/stac/
    auth: {{type: header, header: X-API-Key, value: '${{KEY}}'}}
  - match: gs://bucket/
    auth: {{type: storage, options: {{token: {SECRET}}}}}
  - match: https://pc.example/
    auth: {{type: planetary_computer, subscription_key: '${{PCKEY}}'}}
providers:
  - {{name: own, target: 'https://user:{SECRET}@stac.example/api?key={SECRET}&page=2'}}
"""
    )
    shown = view(cfg)
    text = json.dumps(shown)
    assert SECRET not in text
    assert "pc-sentinel" not in text
    assert shown["credentials"] == [
        {"match": "https://a.example/stac/", "type": "header", "allow_insecure": False},
        {"match": "gs://bucket/", "type": "storage", "allow_insecure": False},
        {
            "match": "https://pc.example/",
            "type": "planetary_computer",
            "allow_insecure": False,
        },
    ]
    assert shown["providers"] == [
        {"name": "own", "target": "https://stac.example/api?key=REDACTED&page=REDACTED"}
    ]
    assert "allow_private_hosts" not in shown
    assert json.loads(text)["limits"]["search"]["pages"] == 9999
    assert json.loads(text)["net"]["hosts"] == {"download.dataspace.copernicus.eu": 4}


@pytest.mark.parametrize("match", ["https://[x/", "https://a:99999/"])
def test_unparsable_credential_prefix_is_refused(match: str) -> None:
    entry = f"{{match: '{match}', auth: {{type: planetary_computer}}}}"
    assert "credentials[0].match" in refused(f"credentials: [{entry}]")
