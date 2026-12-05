"""The ``asset_names`` rules of the config file (§8.1)."""

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from stacfs.assets.rule import Rule
from stacfs.config.load import load
from stacfs.config.model import Config
from stacfs.config.view import view
from stacfs.invalid import Invalid
from stacfs.nodes.payload import Payload
from tests.fakes import DATA, TIF, ls, make, node

EXAMPLE = r"""
asset_names:
  - match: {provider: cdse, collection: sentinel-2-*}
    rules:
      - key: IMG_DATA_Band_(?P<band>B\d[0-9A])_(?P<res>\d+)m_.*
        name: '{band}_{res}m.{ext}'
  - rules:
      - {key: 'B(?P<n>\d+)', name: 'band{n}.{ext}'}
"""
BAND = Rule(re.compile(r"B(?P<n>\d+)"), "band{n}.{ext}")


def test_rules_load_in_order_with_their_globs() -> None:
    found = load(EXAMPLE, {})
    assert isinstance(found, Config)
    assert found.names == (
        Rule(
            re.compile(r"IMG_DATA_Band_(?P<band>B\d[0-9A])_(?P<res>\d+)m_.*"),
            "{band}_{res}m.{ext}",
            provider="cdse",
            collection="sentinel-2-*",
        ),
        BAND,
    )


@pytest.mark.parametrize(
    ("text", "where"),
    [
        ("asset_names: {}", "asset_names must be a list"),
        ("asset_names: [1]", "asset_names[0]"),
        ("asset_names: [{rules: [], other: 1}]", "asset_names[0]"),
        ("asset_names: [{match: {item: x}, rules: []}]", "asset_names[0].match"),
        ("asset_names: [{match: {provider: 1}, rules: []}]", "asset_names[0].match"),
        ("asset_names: [{rules: {}}]", "asset_names[0].rules"),
        ("asset_names: [{rules: [{key: a}]}]", "asset_names[0].rules[0]"),
        ("asset_names: [{rules: [{key: a, name: 1}]}]", "asset_names[0].rules[0]"),
        (
            "asset_names: [{rules: [{key: '(', name: x}]}]",
            "asset_names[0].rules[0].key",
        ),
        (
            "asset_names: [{rules: [{key: a, name: '{x.y}'}]}]",
            "asset_names[0].rules[0].name",
        ),
    ],
)
def test_refusals_name_the_place(text: str, where: str) -> None:
    found = load(text, {})
    assert isinstance(found, Invalid)
    assert where in found.reason


def test_config_rules_come_before_the_default_name(tmp_path: Path) -> None:
    mount = make(tmp_path)
    cdse = replace(mount.sources["cdse"], rules=(BAND,))
    mount = replace(mount, sources=dict(mount.sources) | {"cdse": cdse})
    base = "/cdse/a%2Fb/S2A_1"
    assert {"band04.tif", "band08.jp2"} <= set(ls(mount, base))
    assert "B04.tif" not in ls(mount, base)
    assert node(mount, f"{base}/band04.tif") == Payload(TIF + "?sig=secret", len(DATA))


def test_the_config_view_shows_the_rules() -> None:
    found = load(EXAMPLE, {})
    assert isinstance(found, Config)
    assert json.loads(json.dumps(view(found)))["asset_names"][1] == {
        "provider": "*",
        "collection": "*",
        "key": r"B(?P<n>\d+)",
        "name": "band{n}.{ext}",
    }
