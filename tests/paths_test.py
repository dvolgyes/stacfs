"""Path grammar (§4.1), page names (§5.6), and symlink targets (§4.3)."""

from errno import ENOENT
from pathlib import PurePosixPath

import pytest

from stacfs.errors import StacError
from stacfs.paths.location import Kind, Location
from stacfs.paths.page import page
from stacfs.paths.page_name import page_name
from stacfs.paths.parse import parse
from stacfs.paths.target import target

P = frozenset({"pc", "es"})


def loc(path: str) -> Location:
    return parse(path, P)


@pytest.mark.parametrize(
    ("path", "kind", "parts", "rest"),
    [
        ("/", "object", (), ()),
        ("/.stac/errors.log", "object", (".stac", "errors.log"), ()),
        ("/llms.txt", "object", ("llms.txt",), ()),
        ("/pc", "object", ("pc",), ()),
        (
            "/pc/s2/item/assets/B04/data.tif",
            "object",
            ("pc", "s2", "item", "assets", "B04", "data.tif"),
            (),
        ),
        ("/pc/s2/@page/0002/x", "object", ("pc", "s2", "@page", "0002", "x"), ()),
        ("/?q=bbox=1,2,3,4", "query", (), ()),
        ("/pc/?q=limit=2", "query", ("pc",), ()),
        ("/pc/s2/?search=limit=2", "query", ("pc", "s2"), ()),
        ("/pc/s2/?q=limit=2/?q=ids=a", "query", ("pc", "s2"), ()),
        ("/?q=limit=2/count.txt", "query", (), ("count.txt",)),
        (
            "/pc/s2/?q=limit=2/@page/0003/x",
            "query",
            ("pc", "s2"),
            ("@page", "0003", "x"),
        ),
        ("/pc/s2/?q=limit=2/@next", "query", ("pc", "s2"), ("@next",)),
        ("/?q=limit=2/pc", "view", ("pc",), ()),
        ("/?q=limit=2/pc/s2", "view", ("pc", "s2"), ()),
        ("/?q=limit=2/pc/s2/@page/0001", "view", ("pc", "s2"), ("@page", "0001")),
        ("/?q=limit=2/pc/s2/x", "link", ("pc", "s2", "x"), ()),
        ("/pc/s2/?q=limit=2/x", "link", ("pc", "s2", "x"), ()),
        ("/?q=a:limit=2/pc/?q=b/s2/?q=ids=x/x", "link", ("pc", "s2", "x"), ()),
        ("/pc/?q=limit=2/filter.json", "query", ("pc",), ("filter.json",)),
        ("/pc/?q=mine", "query", ("pc",), ()),
    ],
)
def test_grammar(
    path: str, kind: Kind, parts: tuple[str, ...], rest: tuple[str, ...]
) -> None:
    got = loc(path)
    assert (got.kind, got.parts, got.rest) == (kind, parts, rest)


@pytest.mark.parametrize(
    "path",
    [
        "/nope",
        "/.stac/a/b",
        "/llms.txt/x",
        "/llms.txt/?q=limit=1",
        "/?q=limit=1/llms.txt",
        "/.stac/?q=limit=1",
        "/pc/s2/item/?q=limit=1",
        "/?q=limit=1/.stac",
        "/?q=limit=1/nope",
        "/?q=limit=1/pc/s2/x/more",
        "/?q=limit=1/count.txt/x",
        "/pc/s2/?q=limit=1/@page/1/x",
        "/pc/s2/@page/1",
        "/pc/s2/@page/01",
        "/pc/s2/@page/00001",
        "/pc/s2/@page/0000",
        "/pc/s2/@page/0002/x/y",
        "/pc/s2/@next/x",
        "/pc/s2/@page/?q=limit=1",
        "/pc/s2/?q=bbox=1",
    ],
)
def test_outside_the_grammar(path: str) -> None:
    with pytest.raises(StacError) as info:
        loc(path)
    assert info.value.code == ENOENT


def test_malformed_segment_reports_its_reason() -> None:
    with pytest.raises(StacError) as info:
        loc("/pc/?q=bbox=1,2")
    assert info.value.code == ENOENT
    assert info.value.message == "bbox needs 4 or 6 numbers"


def test_unknown_object_is_an_expected_miss() -> None:
    with pytest.raises(StacError) as info:
        loc("/nope")
    assert info.value.message == ""


def test_container_of_nested_segment() -> None:
    got = loc("/pc/?q=a:limit=1/s2/?q=b/count.txt")
    assert got.container == ("pc", "?q=a:limit=1", "s2")
    assert got.last.name == "b"


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("0001", 1),
        ("9999", 9999),
        ("0000", None),
        ("1", None),
        ("00001", None),
        ("abcd", None),
    ],
)
def test_page_names(text: str, number: int | None) -> None:
    assert page(text) == number


def test_page_name_bounds() -> None:
    assert page_name(7) == "0007"
    with pytest.raises(ValueError, match="outside"):
        page_name(10000)


@pytest.mark.parametrize(
    ("link", "expected"),
    [
        ("/p/c/?q=A/i", "../i"),
        ("/?q=A/p/c/i", "../../../p/c/i"),
        ("/?q=A/p/c/?q=B/i", "../../../../p/c/i"),
        ("/p/?q=A/c/i", "../../c/i"),
        ("/p/c/@page/0007/i", "../../i"),
        ("/?q=A/p/?q=B/c/?q=C/@page/0002/i", "../../../../../../../p/c/i"),
    ],
)
def test_symlink_targets_resolve_to_the_canonical_item(
    link: str, expected: str
) -> None:
    got = target(link, "/p/c/i")
    assert got == expected
    assert resolve(PurePosixPath(link).parent / got) == "/p/c/i"


def resolve(path: PurePosixPath) -> str:
    out: list[str] = []
    for part in path.parts[1:]:
        if part == "..":
            out.pop()
        else:
            out.append(part)
    return "/" + "/".join(out)
