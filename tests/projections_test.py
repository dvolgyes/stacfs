"""Projections are computed once per cached document and stay exact (§7, §13)."""

from typing import cast

import pytest

from stacfs.names.registry import Names
from stacfs.project.files import files
from stacfs.project.levels import LEVELS
from stacfs.project.projections import Projections

ITEM = LEVELS["item"]
NAMES = Names()
DOC = {"id": "x", "properties": {"a": 1}, "title": "T", "eo:cloud": 3.5}


def test_one_document_is_projected_once() -> None:
    kept = Projections(weight=1 << 20)
    first = kept.files(DOC, ITEM, NAMES)
    assert first == files(DOC, ITEM, NAMES)
    assert kept.files(DOC, ITEM, NAMES) is first


def test_equal_documents_are_projected_apart() -> None:
    kept = Projections(weight=1 << 20)
    twin = DOC.copy()
    assert kept.files(twin, ITEM, NAMES) == kept.files(DOC, ITEM, NAMES)
    assert kept.files(twin, ITEM, NAMES) is not kept.files(DOC, ITEM, NAMES)


def test_level_and_taken_names_select_the_projection() -> None:
    kept = Projections(weight=1 << 20)
    taken = frozenset({"title"})
    assert kept.files(DOC, ITEM, NAMES, taken=taken) == files(
        DOC, ITEM, NAMES, taken=taken
    )
    assert kept.files(DOC, LEVELS["asset"], NAMES) == files(DOC, LEVELS["asset"], NAMES)
    assert "title" in kept.files(DOC, ITEM, NAMES)


def test_a_freed_document_never_answers_for_a_new_one() -> None:
    kept = Projections(weight=1 << 20)
    for i in range(200):
        doc = {"id": str(i)}
        assert kept.files(doc, ITEM, NAMES)["id"] == f"{i}\n".encode()


def test_projections_are_read_only() -> None:
    found = Projections(weight=1 << 20).files(DOC, ITEM, NAMES)
    with pytest.raises(TypeError):
        cast("dict[str, bytes]", found)["id"] = b"y\n"


def test_the_weight_bound_evicts_the_oldest() -> None:
    kept = Projections(weight=1)
    first = kept.files(DOC, ITEM, NAMES)
    kept.files({"id": "other"}, ITEM, NAMES)
    again = kept.files(DOC, ITEM, NAMES)
    assert again is not first
    assert again == first
