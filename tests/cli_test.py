"""The command line: checks, credentials, meta files, assembly, and launch (§3.1, §9.2, §10, D30, D36)."""

import json
import os
import re
import sys
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from errno import EIO
from functools import partial
from pathlib import Path

import httpx2
import pytest
from click.testing import CliRunner
from loguru import logger

from stacfs.assets.rule import Rule
from stacfs.auth.account import Account
from stacfs.auth.cdse import Cdse
from stacfs.auth.header import Header
from stacfs.auth.sas import Sas
from stacfs.auth.sources import PASSWORD, USER
from stacfs.cli import build as building
from stacfs.cli import launch as launching
from stacfs.cli import main as entry
from stacfs.cli.credentials import BLOBS, DOWNLOAD, credentials
from stacfs.cli.envfile import envfile
from stacfs.cli.listing import listing
from stacfs.cli.meta import meta
from stacfs.cli.plan import Plan
from stacfs.cli.prepare import prepare
from stacfs.cli.sources import sources
from stacfs.config.entry import Entry
from stacfs.config.limits import Limits
from stacfs.config.model import Config
from stacfs.config.net import Net
from stacfs.config.pc import Pc
from stacfs.config.zips import Zips
from stacfs.errorlog import ErrorLog
from stacfs.errors import StacError
from stacfs.fs.stacfs import Stacfs
from stacfs.invalid import Invalid
from stacfs.net.fetcher import Fetcher
from stacfs.net.reach import Reach
from stacfs.net.sender import Sender
from stacfs.nodes.packed import Packed
from stacfs.nodes.source import Source
from stacfs.products.tree import tree
from stacfs.providers.builtins import BUILTINS
from stacfs.providers.spec import Spec
from stacfs.tally import Tally
from stacfs.zips.cache import ZipCache
from stacfs.zips.space import Space
from stacfs.zips.unzip import Unzip
from tests.fakes import Backend

ALL = (
    "copernicus_dataspace",
    "earth_search",
    "met_nbs",
    "ms_planetary_computer",
    "nasa_maap",
)
SECRET = "s3cr3t-value"  # pragma: allowlist secret


@pytest.fixture
def lines() -> Iterator[list[str]]:
    found: list[str] = []
    sink = logger.add(lambda m: found.append(str(m)), level="DEBUG")
    yield found
    logger.remove(sink)


@pytest.fixture(autouse=True)
def restore_logger() -> Iterator[None]:
    yield
    logger.remove()
    logger.add(sys.stderr)


def plan_of(
    cwd: Path,
    *,
    config: Path | None = None,
    maps: tuple[str, ...] = (),
    disabled: frozenset[str] = frozenset(),
    login: tuple[str | None, str | None] = (None, None),
    zips: bool = False,
    env: dict[str, str] | None = None,
    dotenv: bool = True,
) -> Plan | Invalid:
    return prepare(
        config=config,
        maps=maps,
        disabled=disabled,
        login=login,
        zips=zips,
        env=env or {},
        dotenv=dotenv,
        cwd=cwd,
    )


def test_envfile_reads_each_value_literally(tmp_path: Path, lines: list[str]) -> None:
    path = tmp_path / ".env"
    assert envfile(path) == {}
    path.write_text(f"{USER}=me\n{PASSWORD}=${{HOME}}x\nOTHER=1\nBARE\n")
    path.chmod(0o600)
    assert envfile(path) == {USER: "me", PASSWORD: "${HOME}x", "OTHER": "1"}
    assert not lines
    path.chmod(0o640)
    envfile(path)
    assert any("can be read by other users" in line for line in lines)
    assert not any("${HOME}x" in line for line in lines)


def test_prepare_defaults(tmp_path: Path) -> None:
    plan = plan_of(tmp_path)
    assert isinstance(plan, Plan)
    assert tuple(s.name for s in plan.specs) == ALL
    assert plan.config == Config()
    assert plan.account is None
    assert not plan.zips


def test_prepare_maps_and_config_providers(tmp_path: Path) -> None:
    config = tmp_path / "c.yaml"
    config.write_text("providers:\n  - {name: own, target: cat.json}\n")
    plan = plan_of(
        tmp_path,
        config=config,
        maps=("usgs=https://stac.example/api",),
        disabled=frozenset(BUILTINS),
        zips=True,
    )
    assert isinstance(plan, Plan)
    assert plan.specs == (
        Spec("own", tmp_path / "cat.json"),
        Spec("usgs", "https://stac.example/api"),
    )
    assert plan.zips


@pytest.mark.parametrize(
    ("make", "reason"),
    [
        (partial(plan_of, maps=("nope",)), "--map nope: expected NAME=TARGET"),
        (
            partial(plan_of, maps=("a=ftp://x/c.json",)),
            "provider a: unsupported scheme ftp",
        ),
        (
            partial(plan_of, maps=("earth_search=https://x/",)),
            "two providers are named earth_search",
        ),
        (partial(plan_of, disabled=frozenset({"x"})), "unknown built-in provider x"),
        (
            partial(plan_of, login=("me", None)),
            f"CDSE password missing: give --cdse-pass or {PASSWORD}",
        ),
    ],
)
def test_prepare_refusals(
    tmp_path: Path, make: Callable[[Path], Plan | Invalid], reason: str
) -> None:
    found = make(tmp_path)
    assert isinstance(found, Invalid)
    assert found.reason == reason


def test_prepare_refuses_a_bad_config(tmp_path: Path) -> None:
    config = tmp_path / "c.yaml"
    config.write_text("nope: 1\n")
    found = plan_of(tmp_path, config=config)
    assert isinstance(found, Invalid)
    assert found.reason.startswith(f"{config}: ")


def test_login_precedence(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text(f"{USER}=file\n{PASSWORD}=file\n")
    (tmp_path / ".env.local").write_text(f"{USER}=local\n")
    env = {PASSWORD: "env"}  # pragma: allowlist secret
    plan = plan_of(tmp_path, env=env)
    assert isinstance(plan, Plan)
    assert plan.account == Account("local", "env")
    plan = plan_of(tmp_path, env=env, login=("cli", None))
    assert isinstance(plan, Plan)
    assert plan.account == Account("cli", "env")


def test_env_files_give_config_values_after_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "c.yaml"
    config.write_text(
        "credentials:\n"
        "  - match: https://a.example/\n"
        "    auth: {type: header, header: '${A}${B}${C}', value: v}\n"
    )
    (tmp_path / ".env").write_text("A=file\nB=file\nC=file\n")
    (tmp_path / ".env.local").write_text("A=local\nB=local\n")
    monkeypatch.delenv("C", raising=False)
    plan = plan_of(tmp_path, config=config, env={"A": "env"})
    assert isinstance(plan, Plan)
    [found] = plan.config.credentials
    assert found.auth == Header("envlocalfile", "v")
    assert "C" not in os.environ


def test_a_config_name_that_no_source_has_stops_the_mount(tmp_path: Path) -> None:
    config = tmp_path / "c.yaml"
    config.write_text("default_limit: '${NOWHERE}'\n")
    (tmp_path / ".env").write_text("OTHER=1\n")
    found = plan_of(tmp_path, config=config)
    assert isinstance(found, Invalid)
    assert "NOWHERE is not set" in found.reason


def test_no_dot_env_leaves_the_env_files_unread(
    tmp_path: Path, lines: list[str]
) -> None:
    config = tmp_path / "c.yaml"
    config.write_text("default_limit: '${LIMIT}'\n")
    (tmp_path / ".env").write_text(f"LIMIT=5\n{USER}=file\n{PASSWORD}=file\n")
    found = plan_of(tmp_path, config=config, dotenv=False)
    assert isinstance(found, Invalid)
    assert "LIMIT is not set" in found.reason
    plan = plan_of(tmp_path, dotenv=False)
    assert isinstance(plan, Plan)
    assert plan.account is None
    assert not lines


def test_login_is_ignored_without_its_provider(tmp_path: Path) -> None:
    plan = plan_of(tmp_path, login=("me", None), disabled=frozenset({"cdse"}))
    assert isinstance(plan, Plan)
    assert plan.account is None


def offline() -> httpx2.Client:
    return httpx2.Client(transport=httpx2.MockTransport(lambda _: httpx2.Response(500)))


def test_builtin_credentials_follow_the_enabled_providers() -> None:
    client = offline()
    cdse = Cdse(client, None)
    every = tuple(BUILTINS.values())
    found = credentials(
        (), every, Sender(client, Net(), lambda _: None), cdse, margin=60
    )
    assert [c.match for c in found] == [BLOBS, DOWNLOAD]
    assert isinstance(found[0].auth, Sas)
    assert found[1].auth is cdse
    assert not credentials(
        (), (BUILTINS["maap"],), Sender(client, Net(), lambda _: None), cdse, margin=60
    )


def test_config_credentials_come_first_and_replace_builtins() -> None:
    client = offline()
    header = Header("X-Key", SECRET)
    entries = (
        Entry("https://own.example/", header, insecure=True),
        Entry(BLOBS, Pc(key=SECRET)),
    )
    found = credentials(
        entries,
        tuple(BUILTINS.values()),
        Sender(client, Net(), lambda _: None),
        Cdse(client, None),
        margin=60,
    )
    assert [(c.match, c.insecure) for c in found] == [
        ("https://own.example/", True),
        (BLOBS, False),
        (DOWNLOAD, False),
    ]
    assert found[0].auth is header
    assert isinstance(found[1].auth, Sas)


def test_sources_read_cdse_data_through_https_alternates(tmp_path: Path) -> None:
    fetcher = Fetcher(offline(), (), Net())
    specs = (
        BUILTINS["cdse"],
        BUILTINS["mpc"],
        BUILTINS["nbs"],
        Spec("own", "https://x.example/c.json", reach=Reach.LOOPBACK),
    )
    rule = Rule(re.compile("B04"), "red.{ext}")
    lister = tree(lambda _: {"result": []}, ttl=1.0)
    unzip = Unzip(
        fetcher.read,
        ZipCache(Space(tmp_path, Zips()), lambda *_: 0, jump=1, retries=0),
        ttl=1.0,
    )
    found = sources(
        specs,
        {Reach.PUBLIC: fetcher, Reach.LOOPBACK: fetcher},
        Limits(),
        ErrorLog(),
        zips=True,
        rules=(rule,),
        packed=Packed(lister, unzip),
    )
    assert {
        n: (s.alternate, s.zips, s.rules, s.packed.tree, s.packed.unzip, s.spec.reach)
        for n, s in found.items()
    } == {
        "copernicus_dataspace": ("https", True, (rule,), lister, None, Reach.PUBLIC),
        "ms_planetary_computer": (None, False, (rule,), None, None, Reach.PUBLIC),
        "met_nbs": (None, False, (rule,), None, unzip, Reach.PUBLIC),
        "own": (None, False, (rule,), None, None, Reach.LOOPBACK),
    }


def test_providers_json_shows_status() -> None:
    class Broken(Backend):
        def root(self) -> dict[str, object]:
            raise StacError(EIO, "https://x.example/: HTTP 502")

    class Silent(Backend):
        def root(self) -> dict[str, object]:
            raise StacError(EIO, "")

    found = {
        "a": Source(Spec("a", "https://u:p@a.example/?k=v", api=True), Backend()),
        "b": Source(Spec("b", Path("/data/c.json")), Broken()),
        "c": Source(Spec("c", "https://c.example/"), Silent()),
    }
    assert json.loads(listing(found)) == [
        {
            "name": "a",
            "target": "https://a.example/?k=REDACTED",
            "kind": "api",
            "status": "ok",
        },
        {
            "name": "b",
            "target": "/data/c.json",
            "kind": "detected on first access",
            "status": "https://x.example/: HTTP 502",
        },
        {
            "name": "c",
            "target": "https://c.example/",
            "kind": "detected on first access",
            "status": os.strerror(EIO),
        },
    ]


def test_meta_files() -> None:
    log = ErrorLog()
    config = Config(credentials=(Entry("https://own.example/", Header("X", SECRET)),))
    tally = Tally()
    files = meta(config, {}, log, tally, zips=True)
    assert list(files) == [
        ("llms.txt",),
        (".stac", "config.json"),
        (".stac", "providers.json"),
        (".stac", "log.jsonl"),
        (".stac", "stats.json"),
    ]
    settings = bytes(files[".stac", "config.json"]())
    assert json.loads(settings)["cdse_zip"] is True
    assert SECRET.encode() not in settings
    assert json.loads(bytes(files[".stac", "providers.json"]())) == []
    assert bytes(files["llms.txt",]()).startswith(b"# stacfs\n")
    assert bytes(files[".stac", "log.jsonl"]()) == b""
    log.add("/x", "boom")
    assert json.loads(bytes(files[".stac", "log.jsonl"]()))["message"] == "boom"
    tally.host("h.example", "requests")
    assert (
        json.loads(bytes(files[".stac", "stats.json"]()))["hosts"]["h.example"][
            "requests"
        ]
        == 1
    )


class Launched:
    calls: list[tuple[Stacfs, Path, bool, bool]]

    def __init__(self) -> None:
        self.calls = []

    def __call__(
        self, ops: Stacfs, mountpoint: Path, *, foreground: bool, debug: bool
    ) -> None:
        self.calls.append((ops, mountpoint, foreground, debug))
        logger.info("serving")
        logger.debug("detail")


def blob(ops: Stacfs, path: str) -> bytes:
    fh = ops.open(path, os.O_RDONLY)
    data = ops.read(path, 1 << 20, 0, fh)
    ops.release(path, fh)
    return data


@pytest.fixture
def launched(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Launched:
    found = Launched()
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    monkeypatch.setattr(entry, "launch", found)
    monkeypatch.setattr(building, "lookup", lambda host: ["8.8.8.8"])
    monkeypatch.delenv(USER, raising=False)
    monkeypatch.delenv(PASSWORD, raising=False)
    return found


def run(tmp_path: Path, *args: str) -> tuple[int, str]:
    point = tmp_path / "mnt"
    point.mkdir(exist_ok=True)
    result = CliRunner().invoke(
        entry.main, [str(point), "-C", str(tmp_path / "cache"), *args]
    )
    return result.exit_code, result.output


def test_main_passes_no_dot_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NAMED", raising=False)
    (tmp_path / ".env").write_text("NAMED=nope\n")
    config = tmp_path / "c.yaml"
    config.write_text("default_limit: '${NAMED}'\n")
    code, output = run(tmp_path, "-c", str(config), "--no-dot-env")
    assert code == 1
    assert "NAMED is not set" in output
    code, output = run(tmp_path, "-c", str(config))
    assert code == 1
    assert "NAMED is not set" not in output


@pytest.mark.parametrize(
    ("target", "reason"),
    [
        ("https://nowhere.example/", "provider own: nowhere.example does not resolve"),
        ("http://own.example/", "http is only for loopback and private roots"),
        ("ftp://own.example/", "provider own: unsupported scheme ftp"),
    ],
)
def test_main_refuses_a_root_it_cannot_use(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    launched: Launched,
    target: str,
    reason: str,
) -> None:
    monkeypatch.setattr(
        building,
        "lookup",
        lambda host: [] if host == "nowhere.example" else ["8.8.8.8"],
    )
    code, output = run(
        tmp_path, "--no-provider-mpc", "--no-provider-nbs", "-m", f"own={target}"
    )
    assert code == 1
    assert reason in output
    assert not launched.calls


def test_main_mounts_a_private_root_over_http(
    tmp_path: Path, launched: Launched
) -> None:
    code, output = run(tmp_path, "-m", "nas=http://192.168.1.5/catalog.json")
    assert code == 0, output
    assert launched.calls


def test_a_relative_cache_directory_is_emptied_after_libfuse_changes_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, launched: Launched
) -> None:
    def moved(*_: object, **__: object) -> None:
        os.chdir("/")

    monkeypatch.setattr(entry, "launch", moved)
    point = tmp_path / "mnt"
    point.mkdir()
    result = CliRunner().invoke(entry.main, [str(point), "-C", "cache"])
    assert result.exit_code == 0, result.output
    assert not list((tmp_path / "work" / "cache" / "mounts").iterdir())


def test_a_warning_from_before_the_mount_is_in_the_mount_log(
    tmp_path: Path, launched: Launched
) -> None:
    env = tmp_path / "work" / ".env"
    env.write_text("OTHER=1\n")
    env.chmod(0o644)
    code, output = run(tmp_path)
    assert code == 0, output
    [(ops, _, _, _)] = launched.calls
    found = [json.loads(line) for line in blob(ops, "/.stac/log.jsonl").splitlines()]
    assert [f["message"] for f in found] == [f"{env} can be read by other users"]
    assert found[0]["path"] is None


def test_main_mounts_with_defaults(tmp_path: Path, launched: Launched) -> None:
    code, output = run(tmp_path)
    assert code == 0, output
    [(ops, point, foreground, debug)] = launched.calls
    assert (point, foreground, debug) == (tmp_path / "mnt", False, False)
    assert [e[0] for e in ops.readdir("/", 0)][2:] == [".stac", "llms.txt", *ALL]
    assert json.loads(blob(ops, "/.stac/config.json"))["cdse_zip"] is False
    assert not any((tmp_path / "cache" / "mounts").iterdir())


def test_main_flags(tmp_path: Path, launched: Launched) -> None:
    code, output = run(
        tmp_path,
        "--no-provider-mpc",
        "--no-provider-nbs",
        "--cdse-zip",
        "-m",
        "own=https://own.example/",
        "-f",
        "-d",
    )
    assert code == 0, output
    [(ops, _, foreground, debug)] = launched.calls
    assert (foreground, debug) == (True, True)
    names = [e[0] for e in ops.readdir("/", 0)][2:]
    assert names == [
        ".stac",
        "llms.txt",
        "copernicus_dataspace",
        "earth_search",
        "nasa_maap",
        "own",
    ]
    assert json.loads(blob(ops, "/.stac/config.json"))["cdse_zip"] is True


@pytest.mark.parametrize(
    ("args", "shown"),
    [((), ("--foreground",)), (("-f",), ("serving",))],
)
def test_main_logs_to_the_display_only_until_it_detaches(
    tmp_path: Path, launched: Launched, args: tuple[str, ...], shown: tuple[str, ...]
) -> None:
    logfile = tmp_path / "stacfs.log"
    code, output = run(tmp_path, "-l", str(logfile), *args)
    assert code == 0, output
    hidden = {"--foreground", "serving"} - set(shown)
    assert all(word in output for word in shown)
    assert not any(word in output for word in hidden)
    assert "serving" in logfile.read_text()


def test_main_logs_the_mount_and_each_provider_at_info(
    tmp_path: Path, launched: Launched
) -> None:
    logfile = tmp_path / "stacfs.log"
    hidden = [f"--no-provider-{flag}" for flag in BUILTINS]
    target = "https://own.example/catalog.json?key=SECRET"
    code, output = run(tmp_path, *hidden, "-m", f"own={target}", "-l", str(logfile))
    assert code == 0, output
    found = [
        (head.split("|")[1].strip(), text)
        for head, _, text in (line.partition(" - ") for line in logfile.open())
    ]
    assert found[:2] == [
        ("INFO", f"mounting at {tmp_path / 'mnt'}\n"),
        ("INFO", "provider own: https://own.example/catalog.json?key=REDACTED\n"),
    ]
    assert ("INFO", "serving\n") in found
    assert all(level != "DEBUG" for level, _ in found)


def test_help_names_the_authentication_of_each_provider() -> None:
    result = CliRunner().invoke(entry.main, ["--help"])
    assert result.exit_code == 0
    section = result.output.partition("Authentication")[2]
    rows = [line.split()[0] for line in section.splitlines() if line[4:5].strip()]
    assert rows[: len(ALL)] == [spec.name for spec in BUILTINS.values()]
    for word in ("--cdse-user", "--cdse-pass", USER, PASSWORD, ".env.local", ".env"):
        assert word in section
    for kind in ("header", "command", "aws_profile", "storage", "planetary_computer"):
        assert kind in section
    assert max(map(len, result.output.splitlines())) <= 80


def test_open_is_a_debug_line(tmp_path: Path, records: list[tuple[str, str]]) -> None:
    plan = plan_of(tmp_path, disabled=frozenset(BUILTINS))
    assert isinstance(plan, Plan)
    with ExitStack() as stack:
        blob(entry.build(plan, tmp_path, stack, ErrorLog()), "/llms.txt")
    assert ("DEBUG", "open /llms.txt") in records


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("-m", "nope"), "--map nope: expected NAME=TARGET"),
        (("--cdse-user", "me"), "CDSE password missing"),
    ],
)
def test_main_refusals(
    tmp_path: Path, launched: Launched, args: tuple[str, ...], message: str
) -> None:
    code, output = run(tmp_path, *args)
    assert code == 1
    assert message in output
    assert not launched.calls


def test_main_refuses_a_cache_inside_the_mount(
    tmp_path: Path, launched: Launched
) -> None:
    code, output = run(tmp_path, "-C", str(tmp_path / "mnt" / "c"))
    assert code == 1
    assert "inside the mount point" in output
    assert not launched.calls


def test_the_mount_log_keeps_warnings_until_the_mount_ends(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, launched: Launched
) -> None:
    seen: list[Stacfs] = []

    def serving(ops: Stacfs, *_: object, **__: object) -> None:
        seen.append(ops)
        logger.warning("GET https://a.example/b: ReadTimeout; retry 1 of 3 in 0.5 s")
        logger.info("quiet")

    monkeypatch.setattr(entry, "launch", serving)
    code, output = run(tmp_path)
    assert code == 0, output
    logger.warning("late")
    [found] = blob(seen[0], "/.stac/log.jsonl").splitlines()
    assert json.loads(found)["message"].endswith("retry 1 of 3 in 0.5 s")


def test_destroy_closes_the_mount(tmp_path: Path) -> None:
    plan = plan_of(tmp_path, disabled=frozenset(BUILTINS))
    assert isinstance(plan, Plan)
    closed: list[str] = []
    with ExitStack() as stack:
        stack.callback(closed.append, "closed")
        ops = entry.build(plan, tmp_path, stack, ErrorLog())
        ops.destroy("/")
        assert closed == ["closed"]
    assert closed == ["closed"]


def test_launch_passes_the_kernel_options(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    seen: list[tuple[tuple[object, ...], dict[str, object]]] = []
    monkeypatch.setattr(launching, "_Direct", lambda *a, **kw: seen.append((a, kw)))
    plan = plan_of(tmp_path, disabled=frozenset(BUILTINS))
    assert isinstance(plan, Plan)
    with ExitStack() as stack:
        ops = entry.build(plan, tmp_path, stack, ErrorLog())
        launching.launch(ops, tmp_path, foreground=True, debug=False)
    [(args, kw)] = seen
    assert args == (ops, str(tmp_path))
    assert "ro" not in kw
    assert kw == {
        "foreground": True,
        "debug": False,
        "fsname": "stacfs",
        "subtype": "stacfs",
        "use_ino": True,
        "auto_cache": True,
        "entry_timeout": 10,
        "attr_timeout": 10,
        "negative_timeout": 1,
    }
