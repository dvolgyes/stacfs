"""Which collections a filtered view lists (§6.5, D28)."""

import pytest

from stacfs.backends.doc import Doc
from stacfs.invalid import Invalid
from stacfs.query.overlaps import overlaps
from stacfs.query.segment import Segment

COLL: Doc = {
    "id": "s2",
    "extent": {
        "spatial": {"bbox": [[10, 40, 20, 50]]},
        "temporal": {"interval": [["2024-01-01T00:00:00Z", "2024-12-31T00:00:00Z"]]},
    },
}


def listed(text: str, doc: Doc = COLL) -> bool:
    found = Segment.parse(text)
    assert not isinstance(found, Invalid), found
    assert found.query is not None
    return overlaps(found.query, doc)


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("?q=collections=s2", True),
        ("?q=collections=s1,s3", False),
        ("?q=bbox=15,45,16,46", True),
        ("?q=bbox=0,0,1,1", False),
        ("?q=datetime=2024-06-01..2025-06-01", True),
        ("?q=datetime=2023-01-01..2023-06-01", False),
        ("?q=bbox=15,45,16,46&datetime=2023-01-01..2023-06-01", False),
    ],
)
def test_each_bound_can_hide_the_collection(text: str, shown: bool) -> None:
    assert listed(text) is shown


def test_an_open_interval_end_extends_to_the_query() -> None:
    open_end = {"temporal": {"interval": [["2024-01-01T00:00:00Z", None]]}}
    assert listed("?q=datetime=2030-01-01..2030-02-01", COLL | {"extent": open_end})


@pytest.mark.parametrize(
    "extent",
    [
        None,
        {},
        {"spatial": {"bbox": []}, "temporal": {"interval": []}},
        {"spatial": {"bbox": ["x"]}, "temporal": {"interval": [["x"]]}},
        {"temporal": {"interval": [["not a time", "2024-01-01T00:00:00Z"]]}},
    ],
)
def test_an_unusable_extent_does_not_hide_the_collection(extent: object) -> None:
    doc = {"id": "s2", "extent": extent}
    assert listed("?q=bbox=0,0,1,1&datetime=2023-01-01..2023-06-01", doc)
