"""The examples in ``llms.txt`` are valid for the parsers they describe."""

import re
from importlib.resources import files

import pytest

from stacfs.invalid import Invalid
from stacfs.query.body import body
from stacfs.query.segment import PREFIXES, Segment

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
