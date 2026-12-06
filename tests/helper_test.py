"""Tokens from operator commands: runs, renewal, failures, and mount start (§9.2)."""

import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from errno import EACCES
from pathlib import Path

import httpx2
import pytest
from loguru import logger

from stacfs.auth.command import Command
from stacfs.auth.credential import Credential
from stacfs.auth.held import Held
from stacfs.auth.helper import Helper
from stacfs.auth.issued import Issued
from stacfs.cli.start import start
from stacfs.cli.trust import trust
from stacfs.config.entry import Entry
from stacfs.config.net import Net
from stacfs.errors import StacError
from stacfs.invalid import Invalid
from stacfs.net.fetcher import Fetcher

MATCH = "https://data.example/"
SECRET = "s3cr3t-token"  # pragma: allowlist secret
STEPS = """
import pathlib, sys
log = pathlib.Path(sys.argv[1])
runs = len(log.read_text()) if log.exists() else 0
log.write_text("x" * (runs + 1))
steps = sys.argv[2:]
code, _, out = steps[min(runs, len(steps) - 1)].partition(":")
sys.stdout.write(out)
sys.exit(int(code))
"""


@dataclass
class Clock:
    """Monotonic seconds that a test sets."""

    now: float = 0.0

    def __call__(self) -> float:
        return self.now


@dataclass(frozen=True)
class Script:
    """A command that prints its steps in turn, and counts its runs.

    Each step is ``{exit status}:{output}``; the last step repeats.
    """

    log: Path
    steps: tuple[str, ...]

    def argv(self) -> tuple[str, ...]:
        return (sys.executable, "-I", "-S", "-c", STEPS, str(self.log), *self.steps)

    def runs(self) -> int:
        return len(self.log.read_text()) if self.log.exists() else 0


def scripted(
    tmp_path: Path, *steps: str, clock: Clock | None = None, **fields: object
) -> tuple[Helper, Script]:
    script = Script(tmp_path / "runs", steps)
    command = Command.parse({"command": list(script.argv())} | fields)
    assert command is not None
    return Helper(command, MATCH, margin=300.0, clock=clock or Clock()), script


def headers(helper: Helper) -> tuple[tuple[str, str], ...]:
    return helper.sign(f"{MATCH}x").headers


def refusal(helper: Helper) -> str:
    with pytest.raises(StacError) as caught:
        helper.sign(f"{MATCH}x")
    assert caught.value.code == EACCES
    return caught.value.message


def token(value: str, life: int) -> str:
    return f'0:{{"token": "{value}", "expires_in": {life}}}'


def test_plain_output_fills_the_bearer_header(tmp_path: Path) -> None:
    helper, script = scripted(tmp_path, "0:  tok\n")
    assert headers(helper) == (("Authorization", "Bearer tok"),)
    assert headers(helper) == (("Authorization", "Bearer tok"),)
    assert script.runs() == 1


def test_header_and_scheme_are_configurable(tmp_path: Path) -> None:
    helper, _ = scripted(tmp_path, "0:tok", header="X-API-Key", scheme="")
    assert headers(helper) == (("X-API-Key", "tok"),)


@pytest.mark.parametrize(
    ("steps", "fields"),
    [
        ((token("a", 100), token("b", 100)), {}),
        (("0:a", "0:b"), {"ttl": 100}),
    ],
)
def test_a_token_is_replaced_before_it_expires(
    tmp_path: Path, steps: tuple[str, ...], fields: dict[str, object]
) -> None:
    clock = Clock()
    helper, script = scripted(tmp_path, *steps, clock=clock, **fields)
    assert headers(helper) == (("Authorization", "Bearer a"),)
    clock.now = 49.0
    assert headers(helper) == (("Authorization", "Bearer a"),)
    clock.now = 50.0
    assert headers(helper) == (("Authorization", "Bearer b"),)
    assert script.runs() == 2


def test_a_token_is_replaced_in_the_background_before_it_expires(
    tmp_path: Path,
) -> None:
    clock = Clock()
    jobs: list[Callable[[], None]] = []
    script = Script(tmp_path / "runs", (token("a", 100), token("b", 100)))
    command = Command.parse({"command": list(script.argv())})
    assert command is not None
    helper = Helper(command, MATCH, margin=300.0, clock=clock, run=jobs.append)
    assert headers(helper) == (("Authorization", "Bearer a"),)
    clock.now = 50.0
    assert headers(helper) == (("Authorization", "Bearer a"),)
    assert headers(helper) == (("Authorization", "Bearer a"),)
    assert (script.runs(), len(jobs)) == (1, 1)
    jobs.pop()()
    assert headers(helper) == (("Authorization", "Bearer b"),)
    assert script.runs() == 2


def test_a_failed_run_keeps_an_unexpired_token(tmp_path: Path) -> None:
    clock = Clock()
    helper, script = scripted(tmp_path, token("a", 100), "1:", clock=clock)
    assert headers(helper) == (("Authorization", "Bearer a"),)
    clock.now = 60.0
    assert headers(helper) == (("Authorization", "Bearer a"),)
    clock.now = 100.0
    assert "exited with status 1" in refusal(helper)
    assert script.runs() == 3


@pytest.mark.parametrize(
    ("step", "reason"),
    [
        (f"3:{SECRET}", "exited with status 3"),
        (f"0:{SECRET}\r\nX-Evil: 1", "visible ASCII"),
        ("0:", "visible ASCII"),
    ],
)
def test_a_failure_names_the_prefix_not_the_output(
    tmp_path: Path, step: str, reason: str
) -> None:
    helper, _ = scripted(tmp_path, step)
    message = refusal(helper)
    assert reason in message
    assert MATCH in message
    assert SECRET not in message


def test_a_missing_program(tmp_path: Path) -> None:
    helper = Helper(Command((str(tmp_path / "missing"),)), MATCH)
    assert "cannot run the command" in refusal(helper)


def test_a_hanging_command_is_stopped() -> None:
    command = Command(
        (sys.executable, "-c", "import time; time.sleep(30)"), timeout=0.3
    )
    began = time.monotonic()
    assert "timed out after 0.3 s" in refusal(Helper(command, MATCH))
    assert time.monotonic() - began < 10


def test_a_failing_command_runs_once_per_cooldown(tmp_path: Path) -> None:
    clock = Clock()
    helper, script = scripted(tmp_path, "1:", clock=clock)
    _ = refusal(helper)
    clock.now = 29.0
    _ = refusal(helper)
    assert script.runs() == 1
    clock.now = 30.0
    _ = refusal(helper)
    assert script.runs() == 2


def test_a_refused_token_is_replaced_once_per_cooldown(tmp_path: Path) -> None:
    clock = Clock()
    helper, script = scripted(tmp_path, "0:a", "0:b", clock=clock)
    assert headers(helper) == (("Authorization", "Bearer a"),)
    clock.now = 10.0
    assert helper.renew()
    assert headers(helper) == (("Authorization", "Bearer a"),)
    clock.now = 30.0
    assert helper.renew()
    assert headers(helper) == (("Authorization", "Bearer b"),)
    assert script.runs() == 2


def test_a_401_gets_one_new_token_and_one_retry(tmp_path: Path) -> None:
    clock = Clock()
    helper, script = scripted(tmp_path, "0:a", "0:b", clock=clock)
    found = (Credential(MATCH, helper),)
    assert start(found) == found
    seen: list[str | None] = []

    def server(req: httpx2.Request) -> httpx2.Response:
        seen.append(req.headers.get("Authorization"))
        ok = req.headers.get("Authorization") == "Bearer b"
        return httpx2.Response(200, json={}) if ok else httpx2.Response(401)

    client = httpx2.Client(transport=httpx2.MockTransport(server))
    fetcher = Fetcher(client, found, Net())
    clock.now = 40.0
    assert not fetcher.json(f"{MATCH}x")
    assert seen == ["Bearer a", "Bearer b"]
    assert script.runs() == 2


def test_start_stops_at_the_first_failure(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    good, _ = scripted(tmp_path / "a", "0:a")
    bad, _ = scripted(tmp_path / "b", f"2:{SECRET}")
    found = start((Credential(MATCH, good), Credential(MATCH, bad)))
    assert isinstance(found, Invalid)
    assert "exited with status 2" in found.reason
    assert SECRET not in found.reason


def test_reprs_hide_secrets() -> None:
    shown = repr(
        (
            Command(("/bin/tok", SECRET)),
            Held(f"Bearer {SECRET}"),
            Issued(SECRET),
        )
    )
    assert SECRET not in shown


@pytest.fixture
def lines() -> Iterator[list[str]]:
    found: list[str] = []
    sink = logger.add(lambda m: found.append(str(m)), level="WARNING")
    yield found
    logger.remove(sink)


def entry(program: str) -> Entry:
    return Entry(MATCH, Command((program, SECRET)))


@pytest.mark.parametrize(
    ("mode", "program", "warned"),
    [
        (0o600, "/bin/tok", set()),
        (0o644, "/bin/tok", set()),
        (0o620, "/bin/tok", {"other users can change"}),
        (0o602, "/bin/tok", {"other users can change"}),
        (0o600, "tok", {"through PATH"}),
    ],
)
def test_trust_warnings(
    tmp_path: Path, lines: list[str], mode: int, program: str, warned: set[str]
) -> None:
    path = tmp_path / "config.yaml"
    path.write_text("")
    path.chmod(mode)
    trust(path, (entry(program),))
    keys = ("other users can change", "through PATH")
    assert {k for k in keys if any(k in line for line in lines)} == warned
    assert not any(SECRET in line for line in lines)


def test_trust_ignores_configs_without_commands(
    tmp_path: Path, lines: list[str]
) -> None:
    trust(tmp_path / "missing.yaml", ())
    assert not lines
