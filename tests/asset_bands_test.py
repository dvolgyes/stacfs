"""The ``asset_bands`` table of the config file (§8.5)."""

import json
import re

import pytest

from stacfs.config.load import load
from stacfs.config.model import Config
from stacfs.config.view import view
from stacfs.invalid import Invalid
from stacfs.vrt.fill import Fill

EXAMPLE = r"""
asset_bands:
  - match: {provider: mpc, collection: sentinel-2-*}
    rules:
      - key: B0\d
        bands: [{data_type: uint16, nodata: 0}]
  - rules:
      - {key: dem, bands: [{data_type: float32, nodata: nan}, {data_type: float32}]}
"""


def test_fills_load_in_order_with_their_globs() -> None:
    found = load(EXAMPLE, {})
    assert isinstance(found, Config)
    assert found.bands == (
        Fill(re.compile(r"B0\d"), (("uint16", 0),), "mpc", "sentinel-2-*"),
        Fill(re.compile("dem"), (("float32", "nan"), ("float32", None))),
    )


@pytest.mark.parametrize(
    ("text", "where"),
    [
        ("asset_bands: {}", "asset_bands must be a list"),
        ("asset_bands: [{rules: [], match: {x: 1}}]", "asset_bands[0].match"),
        ("asset_bands: [{rules: [{key: a}]}]", "asset_bands[0].rules[0]"),
        ("asset_bands: [{rules: [{key: '(', bands: []}]}]", "asset_bands[0].rules[0]"),
        (
            "asset_bands: [{rules: [{key: a, bands: []}]}]",
            "asset_bands[0].rules[0].bands",
        ),
        (
            "asset_bands: [{rules: [{key: '(', bands: [{data_type: uint8}]}]}]",
            "asset_bands[0].rules[0].key",
        ),
        (
            "asset_bands: [{rules: [{key: a, bands: [{data_type: uint9}]}]}]",
            "asset_bands[0].rules[0].bands[0]",
        ),
        (
            "asset_bands: [{rules: [{key: a, bands: [{data_type: uint8, nodata: x}]}]}]",
            "asset_bands[0].rules[0].bands[0]",
        ),
        (
            "asset_bands: [{rules: [{key: a, bands: [{data_type: uint8, nodata: .inf}]}]}]",
            "asset_bands[0].rules[0].bands[0]",
        ),
        (
            "asset_bands: [{rules: [{key: a, bands: [{data_type: uint8, nodata: true}]}]}]",
            "asset_bands[0].rules[0].bands[0]",
        ),
        (
            "asset_bands: [{rules: [{key: a, bands: [{data_type: uint8, scale: 2}]}]}]",
            "asset_bands[0].rules[0].bands[0]",
        ),
    ],
)
def test_refusals_name_the_place(text: str, where: str) -> None:
    found = load(text, {})
    assert isinstance(found, Invalid)
    assert where in found.reason
    assert "uint9" not in found.reason


def test_the_config_view_shows_the_table() -> None:
    found = load(EXAMPLE, {})
    assert isinstance(found, Config)
    assert json.loads(json.dumps(view(found)))["asset_bands"][1] == {
        "provider": "*",
        "collection": "*",
        "key": "dem",
        "bands": [{"data_type": "float32", "nodata": "nan"}, {"data_type": "float32"}],
    }
