"""The config and the output format of credential commands (§9.2)."""

import pytest

from stacfs.auth.command import Command
from stacfs.auth.issued import Issued
from stacfs.auth.printed import LARGEST, printed
from stacfs.config.entry import Entry
from stacfs.config.load import load
from stacfs.config.model import Config
from stacfs.config.view import view
from stacfs.invalid import Invalid

SECRET = "s3cr3t-token"  # pragma: allowlist secret


@pytest.mark.parametrize(
    ("out", "found"),
    [
        (b"tok", Issued("tok")),
        (b"  tok\n\n", Issued("tok")),
        (b"[x]", Issued("[x]")),
        (b'\n {"token": "t", "expires_in": 60}\n', Issued("t", 60.0)),
        (b'{"token": "t", "expires_in": 0.5, "other": [1]}', Issued("t", 0.5)),
        (b'{"token": "t"}', Issued("t")),
    ],
)
def test_output_formats(out: bytes, found: Issued) -> None:
    assert printed(out) == found


@pytest.mark.parametrize(
    "out",
    [
        b"",
        b" \n ",
        f"{SECRET} extra".encode(),
        f"{SECRET}\r\nX-Evil: 1".encode(),
        f"{SECRET}\n{SECRET}".encode(),
        f"tö{SECRET}".encode(),
        b"\xff" + SECRET.encode(),
        SECRET.encode() * (LARGEST // len(SECRET) + 1),
        f'{{"token": "{SECRET}"'.encode(),
        f'{{"secret": "{SECRET}"}}'.encode(),
        b'{"token": 5}',
        f'{{"token": "{SECRET}", "expires_in": 0}}'.encode(),
        f'{{"token": "{SECRET}", "expires_in": -1}}'.encode(),
        f'{{"token": "{SECRET}", "expires_in": true}}'.encode(),
        f'{{"token": "{SECRET}", "expires_in": "60"}}'.encode(),
        f'{{"token": "{SECRET}", "expires_in": NaN}}'.encode(),
        f'{{"token": "{SECRET}", "expires_in": Infinity}}'.encode(),
        f'{{"token": "{SECRET} x"}}'.encode(),
    ],
)
def test_refused_output_is_not_quoted(out: bytes) -> None:
    found = printed(out)
    assert isinstance(found, Invalid)
    assert SECRET not in found.reason


def test_command_defaults() -> None:
    assert Command.parse({"command": ["/bin/tok", "-q"]}) == Command(
        ("/bin/tok", "-q"), "Authorization", "Bearer", None, 30.0
    )


def test_command_fields() -> None:
    spec = {
        "command": ["tok"],
        "header": "X-API-Key",
        "scheme": "",
        "ttl": 600,
        "timeout": 2.5,
    }
    assert Command.parse(spec) == Command(("tok",), "X-API-Key", "", 600.0, 2.5)


@pytest.mark.parametrize(
    "spec",
    [
        {},
        {"command": "/bin/tok --print"},
        {"command": []},
        {"command": [""]},
        {"command": ["/bin/tok", 5]},
        {"command": ["/bin/tok", "a\0b"]},
        {"command": ["/bin/tok"], "header": "X Key"},
        {"command": ["/bin/tok"], "header": "X:Key"},
        {"command": ["/bin/tok"], "header": ""},
        {"command": ["/bin/tok"], "scheme": "Bearer x"},
        {"command": ["/bin/tok"], "ttl": 0},
        {"command": ["/bin/tok"], "ttl": True},
        {"command": ["/bin/tok"], "ttl": "60"},
        {"command": ["/bin/tok"], "timeout": -1},
        {"command": ["/bin/tok"], "timeout": float("inf")},
        {"command": ["/bin/tok"], "shell": True},
    ],
)
def test_refused_commands(spec: dict[str, object]) -> None:
    assert Command.parse(spec) is None


def test_config_entry_hides_the_arguments() -> None:
    text = f"""
credentials:
  - match: https://data.example/
    auth: {{type: command, command: [/bin/tok, '--key={SECRET}'], ttl: 60}}
"""
    cfg = load(text, {})
    assert isinstance(cfg, Config)
    command = Command(("/bin/tok", f"--key={SECRET}"), ttl=60.0)
    assert cfg.credentials == (Entry("https://data.example/", command),)
    assert SECRET not in repr(cfg)
    assert SECRET not in str(view(cfg))
    assert view(cfg)["credentials"] == [
        {"match": "https://data.example/", "type": "command", "allow_insecure": False}
    ]


def test_refused_entry_names_the_entry() -> None:
    found = load(
        f"credentials: [{{match: 'https://a/', auth: {{type: command, command: '{SECRET}'}}}}]",
        {},
    )
    assert isinstance(found, Invalid)
    assert "credentials[0]" in found.reason
    assert SECRET not in found.reason
