"""The order of root-scope results over providers (§5.5)."""

import pytest

from stacfs.backends.doc import Doc
from stacfs.results.merge import Hit, merge


def doc(num: int, **props: object) -> Doc:
    return {"id": f"i{num}", "collection": "c", "properties": props.copy()}


def ids(hits: list[Hit]) -> list[str]:
    return [str(hit[1]["id"]) for hit in hits]


def apart(*docs: Doc) -> list[list[Hit]]:
    """Put each document in its own part, so every pair is compared."""
    return [[(f"p{n}", d)] for n, d in enumerate(docs)]


MIXED = (doc(1, n=5), doc(2, n="b"), doc(3), doc(4, n=1), doc(5, n="a"), doc(6, n=True))


def test_merge_concatenates_or_orders() -> None:
    a = [("p", doc(1, n=1)), ("p", doc(2, n=5)), ("p", doc(3))]
    b = [("q", doc(4, n=2)), ("q", doc(5, n="x"))]
    assert ids(merge([a, b], ())) == ["i1", "i2", "i3", "i4", "i5"]
    asc = merge([[a[0], a[1], b[1]], [b[0]]], (("properties.n", "asc"),))
    assert ids(asc) == ["i1", "i4", "i2", "i5"]
    desc = [("p", doc(2, n=5)), ("p", doc(1, n=1)), ("p", doc(3))]
    other = [("q", doc(4, n=2))]
    assert ids(merge([desc, other], (("n", "desc"),))) == ["i2", "i4", "i1", "i3"]


@pytest.mark.parametrize(
    ("direction", "order"),
    [
        ("asc", ["i4", "i1", "i6", "i5", "i2", "i3"]),
        ("desc", ["i1", "i4", "i2", "i5", "i6", "i3"]),
    ],
)
def test_numbers_then_text_then_missing(direction: str, order: list[str]) -> None:
    assert ids(merge(apart(*MIXED), (("n", direction),))) == order


def test_a_field_absent_from_properties_is_read_from_the_item() -> None:
    hits = apart(doc(2), doc(10), doc(1))
    assert ids(merge(hits, (("id", "asc"),))) == ["i1", "i10", "i2"]


def test_later_keys_break_ties_and_full_ties_keep_provider_order() -> None:
    hits = apart(doc(1, a=1, b=2), doc(2, a=1, b=1), doc(3, a=1, b=2))
    assert ids(merge(hits, (("a", "asc"), ("b", "asc")))) == ["i2", "i1", "i3"]
