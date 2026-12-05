"""Name encoding: round trip, reserved characters, long names (§4.2)."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from stacfs.names.encode import encode
from stacfs.names.registry import Names


@given(st.text(min_size=1, max_size=80))
def test_round_trip(name: str) -> None:
    assert Names().decode(encode(name)) == name


@given(st.text(min_size=1, max_size=80))
def test_encoded_is_a_posix_name(name: str) -> None:
    text = encode(name)
    assert "/" not in text
    assert "\0" not in text
    assert text not in {".", ".."}
    assert text[0] not in ".?@"
    assert len(text.encode()) <= 255


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("eo:cloud_cover", "eo:cloud_cover"),
        ("a/b", "a%2Fb"),
        ("50%", "50%25"),
        (".hidden", "%2Ehidden"),
        ("..", "%2E."),
        ("?q=x", "%3Fq=x"),
        ("@next", "%40next"),
        ("a.b?c@d", "a.b?c@d"),
        ("nul\0", "nul%00"),
    ],
)
def test_reserved_characters(name: str, text: str) -> None:
    assert encode(name) == text


@pytest.mark.parametrize("text", ["%41", "a%2fb", "%2", "%ZZ", ".x", "?x", "@x", "%FF"])
def test_non_canonical_names_do_not_decode(text: str) -> None:
    assert Names().decode(text) is None


def test_long_name_decodes_only_after_listing() -> None:
    long = "é" * 300
    text = encode(long)
    names = Names()
    assert len(text.encode()) <= 255
    assert text.encode()[:200].decode(errors="ignore") in text
    assert names.decode(text) is None
    assert names.name(long) == text
    assert names.decode(text) == long


def test_registry_forgets_oldest() -> None:
    names = Names(size=1)
    first, second = "a" * 300, "b" * 300
    names.name(first)
    names.name(second)
    assert names.decode(encode(first)) is None
    assert names.decode(encode(second)) == second


def test_empty_name_never_decodes() -> None:
    assert encode("") == ""
    assert Names().decode("") is None


def test_literal_name_with_hash_shape_stays_distinct() -> None:
    long = "x" * 300
    literal = encode(long)
    assert encode(literal) != literal
    assert Names().decode(encode(literal)) == literal
