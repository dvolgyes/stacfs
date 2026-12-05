"""Providers: built-in records, mapped targets, name rules, title names (§3.1, D33)."""

from pathlib import Path

import pytest

from stacfs.config.mapped import Mapped
from stacfs.invalid import Invalid
from stacfs.providers.assemble import assemble
from stacfs.providers.builtins import BUILTINS
from stacfs.providers.spec import Spec
from stacfs.providers.target import target
from stacfs.providers.titles import naming

CWD = Path("/work")


def names(found: tuple[Spec, ...] | Invalid) -> list[str]:
    assert not isinstance(found, Invalid), found
    return [spec.name for spec in found]


def test_builtins_are_enabled_by_default_and_sorted() -> None:
    assert names(assemble((), (), CWD)) == [
        "copernicus_dataspace",
        "earth_search",
        "met_nbs",
        "ms_planetary_computer",
        "nasa_maap",
    ]
    assert all(spec.api for spec in BUILTINS.values())
    assert [f for f, spec in BUILTINS.items() if spec.titles] == ["nbs"]


def test_disabled_builtins_and_mapped_providers() -> None:
    mapped = (Mapped("usgs", "https://stac.example/api"), Mapped("own", "cat.json"))
    found = assemble(("mpc", "nbs", "cdse", "maap", "earth-search"), mapped, CWD)
    assert found == (
        Spec("own", CWD / "cat.json"),
        Spec("usgs", "https://stac.example/api"),
    )


@pytest.mark.parametrize(
    ("disabled", "mapped", "reason"),
    [
        (("nope",), (), "unknown built-in provider nope"),
        (
            (),
            (Mapped("earth_search", "https://x/"),),
            "two providers are named earth_search",
        ),
        (
            ("earth-search",),
            (Mapped("a", "https://x/"), Mapped("a", "https://y/")),
            "two providers are named a",
        ),
        ((), (Mapped("a", "ftp://x/c.json"),), "provider a: unsupported scheme ftp"),
    ],
)
def test_refused_provider_sets(
    disabled: tuple[str, ...], mapped: tuple[Mapped, ...], reason: str
) -> None:
    found = assemble(disabled, mapped, CWD)
    assert isinstance(found, Invalid)
    assert found.reason == reason


def test_disabling_a_builtin_frees_its_name() -> None:
    found = assemble(("earth-search",), (Mapped("earth_search", "https://x/"),), CWD)
    assert Spec("earth_search", "https://x/") in (
        found if isinstance(found, tuple) else ()
    )


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://a.example/stac/v1", "https://a.example/stac/v1"),
        ("s3://bucket/catalog.json", "s3://bucket/catalog.json"),
        ("gs://b/c.json", "gs://b/c.json"),
        ("az://c/x.json", "az://c/x.json"),
        ("file:///data/my%20cat.json", Path("/data/my cat.json")),
        ("file://localhost/data/c.json", Path("/data/c.json")),
        ("cat/catalog.json", CWD / "cat/catalog.json"),
        ("/abs/catalog.json", Path("/abs/catalog.json")),
    ],
)
def test_target(text: str, expected: str | Path) -> None:
    assert target(text, CWD) == expected


@pytest.mark.parametrize(
    "text",
    [
        "file://host/x.json",
        "https:///x",
        "ftp://a/x",
        "data:text/plain,x",
        "https://[x/",
        "https://a:99999/",
    ],
)
def test_refused_target(text: str) -> None:
    assert isinstance(target(text, CWD), Invalid)


def coll(cid: str, title: object = None) -> dict[str, object]:
    return {"id": cid} if title is None else {"id": cid, "title": title}


def test_names_are_encoded_ids_without_titles() -> None:
    found = naming([coll("a/b", "T"), coll("c", "U")], titles=False)
    assert found.names == {"a/b": "a%2Fb", "c": "c"}
    assert found.ids == {"a%2Fb": "a/b", "c": "c"}
    assert not found.notes


def test_titles_name_directories_when_unique_and_plain() -> None:
    uuid = "1765043e-0a90-53e1-b0ca-931e3dee10db"
    found = naming(
        [
            coll(uuid, "S2A-MSI-L2A"),
            coll("d1", "dup"),
            coll("d2", "dup"),
            coll("x", "has space"),
            coll("y", 5),
            coll("z"),
            coll("w", "x"),
            coll("v", "v"),
        ],
        titles=True,
    )
    assert found.names == {
        uuid: "S2A-MSI-L2A",
        "d1": "d1",
        "d2": "d2",
        "x": "x",
        "y": "y",
        "z": "z",
        "w": "w",
        "v": "v",
    }
    assert found.ids["S2A-MSI-L2A"] == uuid
    assert len(found.notes) == 6
    assert not any(n.startswith("collection v:") for n in found.notes)
