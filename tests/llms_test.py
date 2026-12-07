"""``llms.txt``: its examples parse, it names every fixed entry, and it describes this mount."""

import re
from collections.abc import Mapping
from importlib.resources import files
from pathlib import Path

import pytest

from stacfs.assets.rule import Rule
from stacfs.auth.header import Header
from stacfs.cli.meta import meta
from stacfs.config.entry import Entry
from stacfs.config.limits import Limits
from stacfs.config.model import Config
from stacfs.config.search import Search
from stacfs.errorlog import ErrorLog
from stacfs.invalid import Invalid
from stacfs.nodes.folder import Folder
from stacfs.nodes.mount import Mount
from stacfs.nodes.source import Source
from stacfs.paths.reserved import LLMS
from stacfs.providers.builtins import BUILTINS
from stacfs.providers.spec import Spec
from stacfs.query.body import body
from stacfs.query.segment import PREFIXES, Segment
from stacfs.tally import Tally
from tests.fakes import Backend, make, node

SECRET = "s3cr3t-value"  # pragma: allowlist secret

HELP = files("stacfs.cli").joinpath("llms.txt").read_text()
QUOTED = re.findall(r"'([^'\n]*\?(?:q|search)=[^'\n]*)'", HELP)
CODE = re.findall(r"`([^`\n]*\?(?:q|search)=[^`\n]*)`", HELP)
SEGMENTS = sorted(
    {s for p in QUOTED + CODE for s in p.split("/") if Segment.match(s)} - set(PREFIXES)
)
BODIES = re.findall(r"echo '(\{.*\})' >", HELP)


def test_help_has_examples() -> None:
    assert len(SEGMENTS) >= 5
    assert BODIES


@pytest.mark.parametrize("text", SEGMENTS)
def test_every_query_example_parses(text: str) -> None:
    assert isinstance(Segment.parse(text), Segment)


@pytest.mark.parametrize("data", BODIES)
def test_every_written_example_parses(data: str) -> None:
    assert not isinstance(body(data.encode()), Invalid)


@pytest.mark.parametrize(
    ("text", "name"),
    [("?q=eo:cloud_cover@lt=20", "eo"), ("?q=:eo:cloud_cover@lt=20", None)],
)
def test_the_label_rule_is_as_described(text: str, name: str | None) -> None:
    found = Segment.parse(text)
    assert isinstance(found, Segment)
    assert found.name == name


CATALOG = frozenset(
    {
        "cdse",
        "nbs",
        "a%2Fb",
        "other",
        "T",
        "Nice",
        "S2A_1",
        "%2Ehidden",
        "title",
        "id",
        "type",
        "gsd.json",
        "B04",
        "B04.tif",
        "B08",
        "B08.jp2",
        "Product",
        "Product.zip",
        "nohref",
        "nohref.png",
        "thumb",
        "datetime",
        "eo:cloud_cover",
        "file:size",
        "bbox.json",
        "links.json",
        "alternate.json",
    }
)
STARTS = ("/", "/cdse/?q=limit=1", "/cdse/a%2Fb/?q=limit=1", "/?q=limit=1")


def _names(mount: Mount, path: str) -> set[str]:
    found = node(mount, path)
    assert isinstance(found, Folder)
    listed = set(found.names())
    for name, child in found.known().items():
        if isinstance(child, Folder):
            listed |= _names(mount, f"{path.rstrip('/')}/{name}")
    return listed


def test_every_fixed_name_of_the_mount_is_described(tmp_path: Path) -> None:
    mount = make(tmp_path)
    names = set().union(*(_names(mount, p) for p in STARTS))
    fixed = {
        re.sub(r"^data\.\w+$", "data.{ext}", n)
        for n in names - CATALOG
        if not n.isdigit()
    }
    missing = sorted(
        n
        for n in fixed
        if not re.search(rf"(?<![\w.:-]){re.escape(n)}(?![\w.:-])", HELP)
    )
    assert len(fixed) >= 20
    assert not missing


def _live(config: Config, sources: Mapping[str, Source]) -> str:
    text = bytes(
        meta(config, sources, ErrorLog(), Tally(), zips=False)[LLMS,]()
    ).decode()
    assert text.startswith(HELP)
    return text[len(HELP) :]


def test_the_live_section_shows_this_mount(tmp_path: Path) -> None:
    config = Config(
        limits=Limits(search=Search(limit=7, columns=("platform",))),
        credentials=(Entry("https://own.example/", Header("X", SECRET)),),
        names=(Rule(re.compile("B(?P<n>.*)"), "band{n}.{ext}", "own"),),
    )
    mpc = Source(BUILTINS["mpc"], Backend(), rules=config.names)
    url = f"https://own.example/stac?sig={SECRET}"
    mapped = Source(Spec("own", url), Backend(), rules=config.names)
    live = _live(config, {"ms_planetary_computer": mpc, "own": mapped})
    assert live.startswith("\n## This mount\n")
    assert SECRET not in live
    assert "`ms_planetary_computer`" in live
    assert "`own`" in live
    assert "`default_limit`: 7" in live
    assert "`tsv_columns`: `platform`" in live
    assert live.count("`B(?P<n>.*)` → `band{n}.{ext}`") == 1
    assert "`B0[1-9]|B1[0-2]|B8A|AOT|WVP`" in live


def test_a_rule_shows_only_under_the_providers_it_matches() -> None:
    nbs = Source(BUILTINS["nbs"], Backend())
    own = Source(Spec("own", "https://own.example/"), Backend())
    live = _live(Config(), {"met_nbs": nbs, "own": own})
    assert live.count("product.{ext}") == 1
    assert live.index("### `met_nbs`") < live.index("product.{ext}")
    assert live.index("product.{ext}") < live.index("### `own`")
